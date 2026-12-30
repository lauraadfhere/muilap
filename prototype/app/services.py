"""Application services implementing the MUILAP Guard prototype workflow."""
from __future__ import annotations

import copy
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import db
from .core.crypto import EnvelopeCipher, ReceiptSigner, hmac_hex, object_sha256, random_token, sha256_hex
from .core.domain import (
    DRUG_CODE,
    POLICY_VERSION,
    RULE_VERSION,
    canonical_order,
    clinical_note,
    evaluate_checks,
    extract_json_object,
)
from .core.gate import evaluate_gate, issue_permit, permit_digest, snapshot_hash
from .core.vault import (
    answer_hash,
    build_identity_mapping,
    decrypt_mapping,
    encrypt_mapping,
    mapping_digest,
    pseudonymise_text,
    restore_identities,
)
from .llm import MODEL_CHOICES, draft_advice

SIGNER = ReceiptSigner()
HMAC_KEY = random_token(32).encode("ascii")
VAULT_CIPHER = EnvelopeCipher()
VAULT_ID = "local-demo-vault-1"
DEMO_USER = "demo.clinician"


class BlockedAdvice(Exception):
    def __init__(self, reason: str, detail: Any = None):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _order_from_answer(text: str) -> dict[str, Any]:
    obj = extract_json_object(text)
    raw = obj.get("recommendation", obj)
    return canonical_order(
        raw["dose_mg"],
        drug=str(raw.get("drug", DRUG_CODE)),
        route=str(raw.get("route", "oral")),
        per_day=int(raw.get("per_day", 2)),
        duration_days=int(raw.get("duration_days", 5)),
        formulation=str(raw.get("formulation", "tablet")),
        care_setting=str(raw.get("care_setting", "synthetic-demo")),
    )


def _insert_vault_mapping(conn, mapping_id: str, pid: str, mapping: dict[str, str], at: float) -> None:
    encrypted = encrypt_mapping(VAULT_CIPHER, mapping, mapping_id)
    conn.execute(
        "insert into vault_mappings(id,pid,ciphertext,nonce,wrapped_key,wrapped_nonce,created_at) values (?,?,?,?,?,?,?)",
        (
            mapping_id,
            pid,
            encrypted["ciphertext"],
            encrypted["nonce"],
            encrypted["wrapped_key"],
            encrypted["wrapped_nonce"],
            at,
        ),
    )


def _load_vault_mapping(conn, mapping_id: str) -> tuple[dict[str, str], dict[str, Any]]:
    row = conn.execute("select * from vault_mappings where id=?", (mapping_id,)).fetchone()
    if row is None:
        raise KeyError("unknown vault mapping")
    record = {
        "ciphertext": row["ciphertext"],
        "nonce": row["nonce"],
        "wrapped_key": row["wrapped_key"],
        "wrapped_nonce": row["wrapped_nonce"],
    }
    return decrypt_mapping(VAULT_CIPHER, record, mapping_id), dict(row)


def _verify_release_conditions(
    *,
    receipt: dict[str, Any],
    answer_text: str,
    patient: dict[str, Any],
    mapping: dict[str, str],
    now: float,
) -> list[dict[str, Any]]:
    body = receipt["body"]
    results = []

    def add(name: str, ok: bool, detail: str) -> None:
        results.append({"name": name, "pass": bool(ok), "detail": detail})

    add("signature", SIGNER.verify_object(body, receipt["signature"]), "Ed25519 receipt signature")
    add("single_use", True, "receipt is consumed inside the release transaction")
    add("expiry", float(body["t0"]) <= now <= float(body["expires"]), "trusted prototype clock")
    add("answer_binding", answer_hash(answer_text) == body["answer_sha256"], "answer hash matches signed receipt")
    add("patient_binding", patient["pid"] == body["pid"], "patient reference matches")
    add("record_version", int(patient["version"]) == int(body["record_version"]), "same record version as the checks")
    add(
        "freshness",
        snapshot_hash(patient, float(body["t0"]), HMAC_KEY) == body["snapshot_hmac"],
        "current relied-on data fingerprint matches",
    )
    add(
        "mapping_binding",
        mapping_digest(mapping, HMAC_KEY, patient["pid"], body["request_id"]) == body["mapping_hmac"],
        "pseudonym mapping digest matches signed receipt",
    )
    return results


def generate_advice(
    patient_id: str,
    question: str,
    model_key: str = "local",
    *,
    t0: float = 0.0,
) -> dict[str, Any]:
    conn = db.connect()
    patient = db.get_patient(conn, patient_id)
    original_note = clinical_note(patient)
    initial_mapping = build_identity_mapping(patient)
    pseudonymised_note, mapping, detections = pseudonymise_text(original_note, initial_mapping)

    draft = draft_advice(model_key, question, pseudonymised_note, patient)
    answer_text = draft["text"]

    try:
        proposed_order = _order_from_answer(answer_text)
    except Exception as exc:
        raise BlockedAdvice("model output did not contain a valid structured order", {"error": str(exc)}) from exc

    leaked_values = [token for token, value in mapping.items() if value and value in answer_text]
    checks = evaluate_checks(patient, proposed_order, answer_text, t0)
    checks.append(
        {
            "name": "identity_leak_check",
            "pass": not leaked_values,
            "detail": "no mapped identity value appears in the draft" if not leaked_values else "draft contains a mapped identity",
        }
    )
    failed = [c for c in checks if not c["pass"]]
    if failed:
        with db.transaction() as tx:
            db.add_audit(
                tx,
                {
                    "type": "advice_blocked",
                    "pid": patient_id,
                    "failed_checks": [c["name"] for c in failed],
                    "policy_version": POLICY_VERSION,
                },
                at=t0,
            )
        raise BlockedAdvice("deterministic checks failed; no receipt, permit or identity release", failed)

    request_id = str(uuid.uuid4())
    mapping_id = str(uuid.uuid4())
    answer_digest = answer_hash(answer_text)
    dependencies = {
        "declared": ["fixed.allergies", "fixed.medicines", "fixed.weight_kg", "readings.egfr"],
        "captured": ["identity", "fixed", "readings.egfr", "question"],
        "empty_queries": [],
    }
    receipt_body = {
        "receipt_id": str(uuid.uuid4()),
        "request_id": request_id,
        "user": DEMO_USER,
        "pid": patient_id,
        "vault_id": VAULT_ID,
        "vault_mapping_id": mapping_id,
        "record_version": int(patient["version"]),
        "policy_version": POLICY_VERSION,
        "rule_version": RULE_VERSION,
        "answer_sha256": answer_digest,
        "answer_hmac": hmac_hex(HMAC_KEY, {"answer": answer_text, "request_id": request_id}),
        "allowed_pseudonyms": sorted(mapping),
        "mapping_hmac": mapping_digest(mapping, HMAC_KEY, patient_id, request_id),
        "checks": checks,
        "dependencies": dependencies,
        "snapshot_hmac": snapshot_hash(patient, t0, HMAC_KEY),
        "nonce": random_token(16),
        "t0": float(t0),
        "expires": float(t0 + 1.0),
        "model": draft["model"],
        "signer_key_id": SIGNER.key_id,
    }
    receipt = {"body": receipt_body, "signature": SIGNER.sign_object(receipt_body)}
    receipt_digest = object_sha256(receipt)

    with db.transaction() as tx:
        current = db.get_patient(tx, patient_id)
        _insert_vault_mapping(tx, mapping_id, patient_id, mapping, t0)
        db.insert_receipt(tx, receipt, "signed", t0)
        stored_mapping, _ = _load_vault_mapping(tx, mapping_id)
        release_checks = _verify_release_conditions(
            receipt=receipt,
            answer_text=answer_text,
            patient=current,
            mapping=stored_mapping,
            now=t0,
        )
        failed_release = [c for c in release_checks if not c["pass"]]
        if failed_release:
            db.add_audit(
                tx,
                {
                    "type": "release_withheld",
                    "pid": patient_id,
                    "receipt_id": receipt_body["receipt_id"],
                    "failed": [c["name"] for c in failed_release],
                },
                at=t0,
            )
            raise BlockedAdvice("vault release conditions failed", failed_release)

        tx.execute(
            "update receipts set status='released', used_at=? where id=?",
            (t0, receipt_body["receipt_id"]),
        )
        restored_answer = restore_identities(answer_text, stored_mapping, receipt_body["allowed_pseudonyms"])

        permit = issue_permit(
            current,
            proposed_order,
            t0=t0,
            expires=t0 + 24.0,
            parent_receipt_digest=receipt_digest,
            signer=SIGNER,
            hmac_key=HMAC_KEY,
        )
        db.insert_permit(tx, permit, receipt_body["receipt_id"], "active", t0)
        db.add_audit(
            tx,
            {
                "type": "advice_released",
                "pid": patient_id,
                "receipt_id": receipt_body["receipt_id"],
                "receipt_digest": receipt_digest,
                "model": draft["model"],
                "policy_version": POLICY_VERSION,
            },
            at=t0,
        )
        db.add_audit(
            tx,
            {
                "type": "permit_issued",
                "pid": patient_id,
                "permit_id": permit["body"]["permit_id"],
                "permit_digest": permit_digest(permit),
                "parent_receipt_digest": receipt_digest,
            },
            at=t0,
        )

    return {
        "status": "released",
        "patient_id": patient_id,
        "question": question,
        "original_note": original_note,
        "pseudonymised_note": pseudonymised_note,
        "detections": detections,
        "draft": {k: v for k, v in draft.items() if k != "text"},
        "pseudonymised_answer": answer_text,
        "released_answer": restored_answer,
        "order": proposed_order,
        "checks": checks,
        "release_checks": release_checks,
        "receipt": receipt,
        "receipt_digest": receipt_digest,
        "permit": permit,
        "permit_digest": permit_digest(permit),
    }


def check_order(
    permit_id: str,
    order: dict[str, Any],
    *,
    now: float = 6.0,
    override_reason: str | None = None,
) -> dict[str, Any]:
    with db.transaction() as tx:
        permit, permit_row = db.get_permit(tx, permit_id)
        receipt, receipt_row = db.get_receipt(tx, permit_row["receipt_id"])
        patient = db.get_patient(tx, permit_row["pid"])
        recalled = bool(permit_row["recalled_at"] is not None or receipt_row["withdrawn_at"] is not None or permit_row["status"] == "recalled")
        used = bool(permit_row["used_at"] is not None or permit_row["status"] == "used")
        result = evaluate_gate(
            permit,
            order,
            patient,
            now=float(now),
            recalled=recalled,
            used=used,
            hmac_key=HMAC_KEY,
            signer=SIGNER,
        )
        order_id = str(uuid.uuid4())
        db.insert_order(
            tx,
            order_id=order_id,
            permit_id=permit_id,
            pid=patient["pid"],
            order=order,
            decision=result["decision"],
            reason=result["reason"],
            override_reason=override_reason,
            checked_at=float(now),
        )
        if result["decision"] == "ALLOW":
            tx.execute("update permits set status='used', used_at=? where id=?", (float(now), permit_id))
        db.add_audit(
            tx,
            {
                "type": "order_gate_decision",
                "pid": patient["pid"],
                "permit_id": permit_id,
                "order_id": order_id,
                "decision": result["decision"],
                "reason": result["reason"],
            },
            at=float(now),
        )
    return {
        **result,
        "order_id": order_id,
        "permit_id": permit_id,
        "permit_digest": permit_digest(permit),
        "receipt_id": permit_row["receipt_id"],
        "atomic_single_use": True,
    }


def _permit_data_failure(permit: dict[str, Any], patient: dict[str, Any], now: float) -> str | None:
    result = evaluate_gate(
        permit,
        permit["body"]["order"],
        patient,
        now=now,
        recalled=False,
        used=False,
        hmac_key=HMAC_KEY,
        signer=SIGNER,
    )
    if result["decision"] != "FREEZE":
        return None
    if result["reason"] in {"expired or wrong clock", "permit already used"}:
        return None
    return str(result["reason"])


def _scan_recalls(tx, patient: dict[str, Any], now: float) -> list[dict[str, Any]]:
    created: list[dict[str, Any]] = []
    rows = tx.execute(
        "select p.* from permits p join receipts r on r.id=p.receipt_id where p.pid=? and p.status in ('active','used') and r.status='released'",
        (patient["pid"],),
    ).fetchall()
    for row in rows:
        permit = db.artifact_from_row(row)
        reason = _permit_data_failure(permit, patient, now)
        if not reason:
            continue
        existing = tx.execute(
            "select id from recalls where permit_id=? and status='open'",
            (row["id"],),
        ).fetchone()
        if existing:
            continue
        recall_id = str(uuid.uuid4())
        tx.execute(
            "insert into recalls(id,receipt_id,permit_id,pid,reason,status,created_at) values (?,?,?,?,?,?,?)",
            (recall_id, row["receipt_id"], row["id"], patient["pid"], reason, "open", now),
        )
        tx.execute("update permits set status='recalled', recalled_at=? where id=?", (now, row["id"]))
        tx.execute("update receipts set status='withdrawn', withdrawn_at=? where id=?", (now, row["receipt_id"]))
        event = {
            "type": "recall_created",
            "pid": patient["pid"],
            "receipt_id": row["receipt_id"],
            "permit_id": row["id"],
            "recall_id": recall_id,
            "reason": reason,
        }
        db.add_audit(tx, event, at=now)
        created.append({"id": recall_id, "receipt_id": row["receipt_id"], "permit_id": row["id"], "pid": patient["pid"], "reason": reason, "status": "open", "created_at": now})
    return created


def apply_record_change(
    patient_id: str,
    change_type: str,
    *,
    at: float = 6.0,
    value: float | None = None,
) -> dict[str, Any]:
    with db.transaction() as tx:
        patient = db.get_patient(tx, patient_id)
        patient = copy.deepcopy(patient)
        patient["version"] = int(patient["version"]) + 1
        egfr_rows = patient["readings"].setdefault("egfr", [])
        latest = max(egfr_rows, key=lambda r: float(r.get("measured_at", 0))) if egfr_rows else {"value": 60.0}

        detail: dict[str, Any] = {"change_type": change_type}
        if change_type in {"safe_egfr", "fast_fall", "custom_egfr"}:
            if change_type == "safe_egfr":
                new_value = float(latest["value"]) - 2.0
            elif change_type == "fast_fall":
                new_value = float(latest["value"]) - 25.0
            else:
                if value is None:
                    raise ValueError("custom_egfr requires a value")
                new_value = float(value)
            egfr_rows.append({"measured_at": float(at), "filed_at": float(at), "value": new_value, "unit": "mL/min/1.73m2"})
        elif change_type == "late_result":
            new_value = 20.0 if value is None else float(value)
            egfr_rows.append({"measured_at": -1.0, "filed_at": float(at), "value": new_value, "unit": "mL/min/1.73m2"})
        elif change_type == "new_allergy":
            allergies = patient["fixed"].setdefault("allergies", [])
            if "X" not in allergies:
                allergies.append("X")
        elif change_type == "unlisted_weight":
            patient["readings"].setdefault("weight", []).append(
                {"measured_at": float(at), "filed_at": float(at), "value": 40.0 if value is None else float(value), "unit": "kg"}
            )
        elif change_type == "future_result":
            egfr_rows.append({"measured_at": float(at) + 4.0, "filed_at": float(at), "value": 55.0, "unit": "mL/min/1.73m2"})
        else:
            raise ValueError(f"unknown change type {change_type}")

        db.save_patient(tx, patient)
        recalls = _scan_recalls(tx, patient, float(at))
        db.add_audit(
            tx,
            {"type": "record_changed", "pid": patient_id, "change_type": change_type, "new_record_version": patient["version"]},
            at=float(at),
        )
    return {"patient": patient, "recalls_created": recalls, "detail": detail}


def manual_recall(permit_id: str, reason: str = "manual clinician recall", *, now: float = 6.0) -> dict[str, Any]:
    with db.transaction() as tx:
        permit, row = db.get_permit(tx, permit_id)
        existing = tx.execute("select * from recalls where permit_id=? and status='open'", (permit_id,)).fetchone()
        if existing:
            return dict(existing)
        recall_id = str(uuid.uuid4())
        tx.execute(
            "insert into recalls(id,receipt_id,permit_id,pid,reason,status,created_at) values (?,?,?,?,?,?,?)",
            (recall_id, row["receipt_id"], permit_id, row["pid"], reason, "open", now),
        )
        tx.execute("update permits set status='recalled', recalled_at=? where id=?", (now, permit_id))
        tx.execute("update receipts set status='withdrawn', withdrawn_at=? where id=?", (now, row["receipt_id"]))
        db.add_audit(
            tx,
            {"type": "recall_created", "pid": row["pid"], "receipt_id": row["receipt_id"], "permit_id": permit_id, "recall_id": recall_id, "reason": reason},
            at=now,
        )
    return {"id": recall_id, "receipt_id": row["receipt_id"], "permit_id": permit_id, "pid": row["pid"], "reason": reason, "status": "open", "created_at": now}


def acknowledge_recall(recall_id: str, *, now: float = 7.0) -> dict[str, Any]:
    with db.transaction() as tx:
        row = tx.execute("select * from recalls where id=?", (recall_id,)).fetchone()
        if row is None:
            raise KeyError("unknown recall")
        if row["status"] != "acknowledged":
            tx.execute("update recalls set status='acknowledged', acked_at=? where id=?", (now, recall_id))
            db.add_audit(tx, {"type": "recall_acknowledged", "recall_id": recall_id, "permit_id": row["permit_id"], "pid": row["pid"]}, at=now)
    return {"id": recall_id, "status": "acknowledged", "acked_at": now}


def concurrent_single_use_test() -> dict[str, Any]:
    generated = generate_advice("SYN-P1", "Synthetic concurrency fixture: recommend invented drug X dose.", "local")
    permit_id = generated["permit"]["body"]["permit_id"]
    order = generated["order"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: check_order(permit_id, order, now=6.0), range(2)))
    decisions = sorted(r["decision"] for r in results)
    return {
        "permit_id": permit_id,
        "decisions": decisions,
        "allow_count": decisions.count("ALLOW"),
        "freeze_count": decisions.count("FREEZE"),
        "passed": decisions.count("ALLOW") == 1 and decisions.count("FREEZE") == 1,
        "note": "two concurrent linked order commitments against one permit",
    }


def state() -> dict[str, Any]:
    return {
        "patients": db.list_patients(),
        "receipts": db.list_receipts(),
        "permits": db.list_permits(),
        "orders": db.list_orders(),
        "recalls": db.list_recalls(),
        "audit": db.list_audit(),
        "audit_verify": db.verify_audit(),
        "signer_public_key": SIGNER.public_key_hex(),
        "policy_version": POLICY_VERSION,
        "rule_version": RULE_VERSION,
        "models": MODEL_CHOICES,
        "synthetic_only": True,
    }


def reset_demo() -> dict[str, Any]:
    db.reset_database()
    return state()
