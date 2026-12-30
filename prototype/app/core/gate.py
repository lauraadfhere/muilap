"""Order-bound validity-envelope permit issuer and deterministic gate."""
from __future__ import annotations

import copy
from typing import Any

from .crypto import ReceiptSigner, canonical, hmac_hex, object_sha256
from .domain import (
    DEFAULT_BETTER,
    DEFAULT_LIMITS,
    POLICY_VERSION,
    RULE_VERSION,
    fixed_rule_parts,
    moving_rule,
    worst_corner,
)

MIN_STEP_H = 1.0


def normalized_fixed(patient: dict[str, Any]) -> dict[str, Any]:
    fixed = patient.get("fixed", {})
    return {k: sorted(v) if isinstance(v, list) else v for k, v in sorted(fixed.items())}


def fixed_hash(patient: dict[str, Any], hmac_key: bytes) -> str:
    return hmac_hex(hmac_key, {"pid": patient["pid"], "fixed": normalized_fixed(patient)})


def _reading_key(row: dict[str, Any]) -> tuple[float, float, float, str]:
    return (
        float(row.get("measured_at", 0)),
        float(row.get("filed_at", row.get("measured_at", 0))),
        float(row.get("value", 0)),
        str(row.get("unit", "")),
    )


def history_hash(patient: dict[str, Any], t0: float, hmac_key: bytes) -> str:
    """Fingerprint readings measured at or before t0 exactly as filed at signing time."""
    history = {}
    for name, rows in sorted(patient.get("readings", {}).items()):
        selected = [copy.deepcopy(r) for r in rows if float(r.get("measured_at", 0)) <= t0]
        selected.sort(key=_reading_key)
        history[name] = selected
    return hmac_hex(hmac_key, {"pid": patient["pid"], "t0": t0, "history": history})


def snapshot_hash(patient: dict[str, Any], t0: float, hmac_key: bytes) -> str:
    """Fingerprint all data relied on by the advice-release checks."""
    latest = {}
    for name, rows in sorted(patient.get("readings", {}).items()):
        eligible = [r for r in rows if float(r.get("measured_at", 0)) <= t0]
        if eligible:
            row = max(eligible, key=_reading_key)
            latest[name] = {"value": row["value"], "unit": row.get("unit"), "measured_at": row.get("measured_at")}
    return hmac_hex(
        hmac_key,
        {
            "pid": patient["pid"],
            "version": patient.get("version"),
            "fixed": normalized_fixed(patient),
            "latest": latest,
            "t0": t0,
        },
    )


def _latest_at_or_before(rows: list[dict[str, Any]], t0: float) -> dict[str, Any] | None:
    eligible = [r for r in rows if float(r.get("measured_at", 0)) <= t0]
    if not eligible:
        return None
    return max(eligible, key=_reading_key)


def issue_permit(
    patient: dict[str, Any],
    order: dict[str, Any],
    *,
    t0: float,
    expires: float,
    parent_receipt_digest: str,
    signer: ReceiptSigner,
    hmac_key: bytes,
    limits: dict[str, dict[str, Any]] | None = None,
    better: dict[str, str] | None = None,
    permit_id: str | None = None,
    fixed_rule_fn=fixed_rule_parts,
    moving_rule_fn=moving_rule,
) -> dict[str, Any]:
    """Issue a signed order-bound envelope permit or raise ValueError."""
    import uuid

    limits = copy.deepcopy(limits or DEFAULT_LIMITS)
    better = dict(better or DEFAULT_BETTER)
    reading_names = set(patient.get("readings", {}))
    if reading_names != set(limits):
        raise ValueError("coverage failure: every reading type needs an explicit envelope or fingerprint policy")
    missing_direction = [name for name in limits if name not in better]
    if missing_direction:
        raise ValueError(f"missing monotonic direction for {missing_direction}")

    start: dict[str, float] = {}
    for name, limit in limits.items():
        row = _latest_at_or_before(patient["readings"].get(name, []), t0)
        if row is None:
            raise ValueError(f"missing baseline reading for {name}")
        value = float(row["value"])
        if not float(limit["min"]) <= value <= float(limit["max"]):
            raise ValueError(f"{name} baseline outside the envelope")
        start[name] = value

    fixed_ok, fixed_reasons = fixed_rule_fn(patient, order)
    if not fixed_ok:
        raise ValueError("fixed rule failed: " + "; ".join(fixed_reasons))
    corner = worst_corner(limits, better)
    if not moving_rule_fn(corner, order):
        raise ValueError("envelope is not sound at the monotone worst corner")

    body = {
        "permit_id": permit_id or str(uuid.uuid4()),
        "pid": patient["pid"],
        "base_record_version": patient.get("version"),
        "policy_version": POLICY_VERSION,
        "rule_version": RULE_VERSION,
        "order": copy.deepcopy(order),
        "t0": float(t0),
        "expires": float(expires),
        "limits": limits,
        "better": better,
        "start": start,
        "fixed_hash": fixed_hash(patient, hmac_key),
        "history_hash": history_hash(patient, t0, hmac_key),
        "parent_receipt_digest": parent_receipt_digest,
    }
    return {"body": body, "signature": signer.sign_object(body)}


def permit_digest(permit: dict[str, Any]) -> str:
    return object_sha256({"body": permit.get("body"), "signature": permit.get("signature")})


def evaluate_gate(
    permit: dict[str, Any],
    order: dict[str, Any],
    patient: dict[str, Any],
    *,
    now: float,
    recalled: bool,
    used: bool,
    hmac_key: bytes,
    signer: ReceiptSigner,
    policy_version: str = POLICY_VERSION,
    rule_version: str = RULE_VERSION,
) -> dict[str, Any]:
    """Evaluate one permit/order/record snapshot. Missing data or errors freeze."""
    checks: list[dict[str, Any]] = []

    def record(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "pass": bool(ok), "detail": detail})

    def freeze(reason: str) -> dict[str, Any]:
        return {"decision": "FREEZE", "reason": reason, "checks": checks}

    try:
        body = permit["body"]
        signature_ok = signer.verify_object(body, permit.get("signature", ""))
        record("signature", signature_ok, "Ed25519 permit signature")
        if not signature_ok:
            return freeze("bad signature")

        time_ok = float(body["t0"]) <= now <= float(body["expires"])
        record("expiry", time_ok, f"now={now}; validity {body['t0']}..{body['expires']}")
        if not time_ok:
            return freeze("expired or wrong clock")

        policy_ok = body.get("policy_version") == policy_version
        rule_ok = body.get("rule_version") == rule_version
        versions_ok = policy_ok and rule_ok
        record(
            "policy_rule_version",
            versions_ok,
            f"policy {body.get('policy_version')} / rule {body.get('rule_version')}",
        )
        if not versions_ok:
            return freeze("policy or rule version changed")

        record("revocation", not recalled, "permit and parent receipt not recalled")
        if recalled:
            return freeze("recalled")

        record("single_use", not used, "permit has not committed a previous order")
        if used:
            return freeze("permit already used")

        patient_ok = patient.get("pid") == body.get("pid")
        record("patient_binding", patient_ok, "patient reference matches signed permit")
        if not patient_ok:
            return freeze("wrong patient")

        fixed_ok = fixed_hash(patient, hmac_key) == body.get("fixed_hash")
        record("fixed_data", fixed_ok, "allergies, medicines, diagnoses and weight fingerprint")
        if not fixed_ok:
            return freeze("fixed data changed")

        coverage_ok = set(patient.get("readings", {})) == set(body.get("limits", {}))
        record("coverage", coverage_ok, "every reading type is explicitly covered")
        if not coverage_ok:
            return freeze("unlisted value")

        history_ok = history_hash(patient, float(body["t0"]), hmac_key) == body.get("history_hash")
        record("late_result_integrity", history_ok, "no old-measured result was added or changed after signing")
        if not history_ok:
            return freeze("history changed")

        for name, rows in patient.get("readings", {}).items():
            future = [
                r
                for r in rows
                if float(r.get("measured_at", 0)) > now and float(r.get("filed_at", 0)) <= now
            ]
            if future:
                record("future_timestamp", False, f"{name} has a future measurement already filed")
                return freeze("future timestamp")
        record("future_timestamp", True, "no filed future measurements")

        for name, limit in body.get("limits", {}).items():
            rows = patient.get("readings", {}).get(name)
            if rows is None:
                record(f"{name}_presence", False, "missing reading series")
                return freeze("missing data or error")
            after = sorted(
                [r for r in rows if float(body["t0"]) < float(r.get("measured_at", 0)) <= now],
                key=_reading_key,
            )
            prev_t = float(body["t0"])
            prev_v = float(body["start"][name])
            for row in after:
                at = float(row.get("measured_at", 0))
                value = float(row.get("value"))
                rate = abs(value - prev_v) / max(at - prev_t, MIN_STEP_H)
                if rate > float(limit["max_per_hour"]):
                    record(f"{name}_rate", False, f"rate {rate:.3f}/h exceeds {limit['max_per_hour']}/h")
                    return freeze(f"{name} changed too fast")
                prev_t, prev_v = at, value
            record(f"{name}_rate", True, "rate within signed limit")
            if not float(limit["min"]) <= prev_v <= float(limit["max"]):
                record(f"{name}_envelope", False, f"latest {prev_v} outside {limit['min']}..{limit['max']}")
                return freeze(f"{name} outside limits")
            record(f"{name}_envelope", True, f"latest {prev_v} inside envelope")

        if canonical(order) != canonical(body["order"]):
            return {"decision": "HOLD", "reason": "order differs", "checks": checks}
        return {"decision": "ALLOW", "reason": "valid", "checks": checks}
    except Exception as exc:
        record("exception", False, type(exc).__name__)
        return freeze("missing data or error")
