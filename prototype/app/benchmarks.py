"""Validation and benchmark harness for the prototype.

Benchmarks use reproducible synthetic scenarios and, optionally, the openly available
MIMIC-IV Clinical Database Demo v2.2. Invented envelopes are mechanism fixtures only.
"""
from __future__ import annotations

import copy
import csv
import gzip
import random
import statistics
import time
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .core.crypto import ReceiptSigner, random_token, sha256_hex, canonical
from .core.domain import RULE_VERSION, canonical_order, extract_json_object
from .core.gate import evaluate_gate, issue_permit

BASE_DIR = Path(__file__).resolve().parent.parent
MIMIC_DIR = BASE_DIR / "data" / "mimic-demo-2.2"
MIMIC_BASE_URL = "https://physionet.org/files/mimic-iv-demo/2.2/hosp"

SCENARIO_LIMITS = {"egfr": {"min": 30.0, "max": 80.0, "max_per_hour": 1.0, "unit": "mL/min/1.73m2"}}
SCENARIO_BETTER = {"egfr": "higher"}
ORDER = canonical_order(500.0)


def bench_patient(value: float, pid: str = "BENCH-P") -> dict[str, Any]:
    return {
        "pid": pid,
        "version": 1,
        "identity": {"name": "Benchmark Synthetic"},
        "fixed": {"allergies": [], "medicines": ["FixtureMed A"], "diagnoses": [], "weight_kg": 70.0},
        "readings": {"egfr": [{"measured_at": 0.0, "filed_at": 0.0, "value": float(value), "unit": "mL/min/1.73m2"}]},
    }


def scenario_matrix(n: int = 200, seed: int = 42) -> dict[str, Any]:
    rnd = random.Random(seed)
    signer = ReceiptSigner(key_id="benchmark-ed25519")
    hmac_key = random_token(32).encode("ascii")
    expected = {
        "unchanged": "ALLOW",
        "small_change": "ALLOW",
        "dose_altered": "HOLD",
        "limit_crossed": "FREEZE",
        "fast_fall": "FREEZE",
        "new_allergy": "FREEZE",
        "recalled": "FREEZE",
        "late_result": "FREEZE",
        "unlisted_value": "FREEZE",
        "forged_permit": "FREEZE",
        "replayed_permit": "FREEZE",
        "expired": "FREEZE",
        "wrong_patient": "FREEZE",
        "rule_version_changed": "FREEZE",
    }
    methods = ("noGate", "anyChangeBlocks", "envelopeGate")
    score = {m: {"unsafe_allow": 0, "needless_stop": 0, "correct": 0} for m in methods}
    scenario_rows: dict[str, dict[str, Any]] = {}
    times_ms: list[float] = []

    for name, want in expected.items():
        correct = 0
        for i in range(n):
            start = rnd.uniform(50.0, 78.0)
            patient = bench_patient(start, pid=f"BENCH-{i}")
            order = dict(ORDER)
            expires = 200.0 if name == "limit_crossed" else 24.0
            permit = issue_permit(
                patient,
                order,
                t0=0.0,
                expires=expires,
                parent_receipt_digest="benchmark-parent",
                signer=signer,
                hmac_key=hmac_key,
                limits=SCENARIO_LIMITS,
                better=SCENARIO_BETTER,
            )
            now = 6.0
            recalled = False
            used = False
            add = patient["readings"]["egfr"].append

            if name == "small_change":
                add({"measured_at": now, "filed_at": now, "value": start - rnd.uniform(1.0, 5.0), "unit": "mL/min/1.73m2"})
            elif name == "dose_altered":
                order = canonical_order(1000.0)
            elif name == "limit_crossed":
                now = 100.0
                add({"measured_at": now, "filed_at": now, "value": rnd.uniform(10.0, 29.0), "unit": "mL/min/1.73m2"})
            elif name == "fast_fall":
                add({"measured_at": now, "filed_at": now, "value": start - rnd.uniform(20.0, 30.0), "unit": "mL/min/1.73m2"})
            elif name == "new_allergy":
                patient["fixed"]["allergies"].append("X")
            elif name == "recalled":
                recalled = True
            elif name == "late_result":
                add({"measured_at": -1.0, "filed_at": now, "value": 20.0, "unit": "mL/min/1.73m2"})
            elif name == "unlisted_value":
                patient["readings"]["weight"] = [{"measured_at": now, "filed_at": now, "value": 70.0, "unit": "kg"}]
            elif name == "forged_permit":
                permit = copy.deepcopy(permit)
                permit["body"]["order"]["dose_mg"] = 1000.0
            elif name == "replayed_permit":
                used = True
            elif name == "expired":
                now = 30.0
            elif name == "wrong_patient":
                patient = copy.deepcopy(patient)
                patient["pid"] = "BENCH-OTHER"

            active_rule_version = "invented-rule-drugx-egfr-0.2" if name == "rule_version_changed" else RULE_VERSION
            started = time.perf_counter()
            gate_result = evaluate_gate(
                permit,
                order,
                patient,
                now=now,
                recalled=recalled,
                used=used,
                hmac_key=hmac_key,
                signer=signer,
                rule_version=active_rule_version,
            )
            times_ms.append((time.perf_counter() - started) * 1000.0)
            got = gate_result["decision"]
            correct += got == want

            if name == "unchanged":
                any_change = "ALLOW"
            elif name == "dose_altered":
                any_change = "HOLD"
            else:
                any_change = "FREEZE"
            outputs = {"noGate": "ALLOW", "anyChangeBlocks": any_change, "envelopeGate": got}
            for method, output in outputs.items():
                if output == "ALLOW" and want != "ALLOW":
                    score[method]["unsafe_allow"] += 1
                if output != "ALLOW" and want == "ALLOW":
                    score[method]["needless_stop"] += 1
                if output == want:
                    score[method]["correct"] += 1

        scenario_rows[name] = {"expected": want, "correct": correct, "of": n, "accuracy": correct / n}

    sorted_times = sorted(times_ms)
    return {
        "seed": seed,
        "cases_per_scenario": n,
        "scenarios": scenario_rows,
        "method_scores": score,
        "median_ms": statistics.median(times_ms),
        "p95_ms": sorted_times[int(len(sorted_times) * 0.95) - 1],
        "warning": "Expected decisions come from the same specification; this validates implementation fidelity, not clinical safety.",
    }


def random_oracle(n: int = 2000, seed: int = 7) -> dict[str, Any]:
    """Random later eGFR values judged by rerunning the invented moving rule."""
    rnd = random.Random(seed)
    signer = ReceiptSigner(key_id="benchmark-oracle")
    hmac_key = random_token(32).encode("ascii")
    out = {"cases": n, "allowed": 0, "unsafe_allows": 0, "stops_where_rule_passes": 0}
    for _ in range(n):
        start = rnd.uniform(30.0, 80.0)
        patient = bench_patient(start)
        permit = issue_permit(
            patient,
            ORDER,
            t0=0.0,
            expires=200.0,
            parent_receipt_digest="oracle-parent",
            signer=signer,
            hmac_key=hmac_key,
            limits=SCENARIO_LIMITS,
            better=SCENARIO_BETTER,
        )
        now = rnd.uniform(1.0, 150.0)
        new_value = rnd.uniform(5.0, 120.0)
        patient["readings"]["egfr"].append({"measured_at": now, "filed_at": now, "value": new_value, "unit": "mL/min/1.73m2"})
        rule_passes = new_value >= 30.0 and ORDER["dose_mg"] <= 500.0
        result = evaluate_gate(permit, ORDER, patient, now=now, recalled=False, used=False, hmac_key=hmac_key, signer=signer)
        if result["decision"] == "ALLOW":
            out["allowed"] += 1
            out["unsafe_allows"] += int(not rule_passes)
        else:
            out["stops_where_rule_passes"] += int(rule_passes)
    out["theorem_1_target"] = "unsafe_allows must be 0 under the fixture assumptions"
    return out


def counterfactual_dependency() -> dict[str, Any]:
    """One-value-at-a-time dependency test using the guide's intentional omission."""
    base = {"egfr": 60.0, "weight_kg": 70.0, "allergy_x": False, "age": 50.0}

    def check(case: dict[str, Any]) -> bool:
        return case["egfr"] >= 30 and case["weight_kg"] >= 45 and not case["allergy_x"]

    declared = {"egfr", "allergy_x"}
    changes = {"egfr": 20.0, "weight_kg": 40.0, "allergy_x": True, "age": 90.0}
    missed = [k for k, v in changes.items() if check({**base, k: v}) != check(base) and k not in declared]
    return {
        "declared": sorted(declared),
        "missed_dependencies": missed,
        "selective_recheck_allowed": not missed,
        "expected_in_this_fixture": ["weight_kg"],
    }


def audit_tamper_simulation() -> dict[str, Any]:
    events = [
        {"type": "seed", "detail": "fixture"},
        {"type": "permit_issued", "permit_id": "demo"},
        {"type": "order_gate_decision", "decision": "ALLOW"},
    ]
    prev = "0" * 64
    chain = []
    for seq, event in enumerate(events, start=1):
        payload = {"seq": seq, "at": float(seq), "event": event, "prev_hash": prev}
        digest = sha256_hex(canonical(payload))
        chain.append({**payload, "hash": digest})
        prev = digest

    def verify(rows: list[dict[str, Any]]) -> tuple[bool, int | None]:
        previous = "0" * 64
        for expected_seq, row in enumerate(rows, start=1):
            payload = {"seq": row["seq"], "at": row["at"], "event": row["event"], "prev_hash": previous}
            if row["seq"] != expected_seq or row["hash"] != sha256_hex(canonical(payload)):
                return False, row["seq"]
            previous = row["hash"]
        return True, None

    tampered = copy.deepcopy(chain)
    tampered[1]["event"]["decision"] = "FREEZE"
    ok_before, _ = verify(chain)
    ok_after, failed_seq = verify(tampered)
    return {"original_valid": ok_before, "tampered_valid": ok_after, "detected_at_seq": failed_seq, "passed": ok_before and not ok_after}


def _download_if_missing(filename: str) -> Path:
    MIMIC_DIR.mkdir(parents=True, exist_ok=True)
    target = MIMIC_DIR / filename
    if not target.exists():
        url = f"{MIMIC_BASE_URL}/{filename}"
        with urllib.request.urlopen(url, timeout=60) as response, target.open("wb") as out:
            out.write(response.read())
    return target


def _csv_rows(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def _parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def mimic_demo_replay(max_subjects: int = 25) -> dict[str, Any]:
    """Replay public demo creatinine timelines through the mechanism fixture.

    The creatinine envelope is invented for mechanism validation and is not clinical guidance.
    """
    d_labitems_path = _download_if_missing("d_labitems.csv.gz")
    labevents_path = _download_if_missing("labevents.csv.gz")

    creatinine_items = []
    for row in _csv_rows(d_labitems_path):
        if "creatinine" in row.get("label", "").lower() and row.get("fluid", "").lower() == "blood":
            creatinine_items.append((int(row["itemid"]), row["label"]))
    if not creatinine_items:
        raise RuntimeError("no blood creatinine item found in MIMIC demo dictionary")

    candidate_ids = {item for item, _ in creatinine_items}
    counts: dict[int, int] = defaultdict(int)
    for row in _csv_rows(labevents_path):
        item = int(row["itemid"])
        if item in candidate_ids and row.get("valuenum"):
            counts[item] += 1
    if not counts:
        raise RuntimeError("blood creatinine items have no numeric rows in MIMIC demo")
    itemid = max(counts, key=counts.get)
    item_label = next(label for item, label in creatinine_items if item == itemid)

    grouped: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
    for row in _csv_rows(labevents_path):
        if int(row["itemid"]) != itemid or not row.get("valuenum"):
            continue
        try:
            grouped[row["subject_id"]].append((_parse_time(row["charttime"]), float(row["valuenum"])))
        except Exception:
            continue

    limits = {"creatinine": {"min": 0.3, "max": 4.0, "max_per_hour": 0.05, "unit": "mg/dL"}}
    better = {"creatinine": "lower"}
    signer = ReceiptSigner(key_id="mimic-replay-ed25519")
    hmac_key = random_token(32).encode("ascii")
    order = canonical_order(250.0)

    subjects_used = 0
    checkpoints = 0
    decisions = {"ALLOW": 0, "HOLD": 0, "FREEZE": 0}
    reasons: dict[str, int] = defaultdict(int)
    allowed_rule_violations = 0
    freeze_examples = []
    times_ms = []

    for subject_id, rows in sorted(grouped.items(), key=lambda item: item[0]):
        rows = sorted(rows)
        if len(rows) < 3 or not 0.3 <= rows[0][1] <= 4.0:
            continue
        t_start = rows[0][0]
        readings = [
            {
                "measured_at": (at - t_start).total_seconds() / 3600.0,
                "filed_at": (at - t_start).total_seconds() / 3600.0,
                "value": value,
                "unit": "mg/dL",
            }
            for at, value in rows
        ]
        patient = {
            "pid": f"MIMIC-DEMO-{subject_id}",
            "version": 1,
            "identity": {"name": "deidentified public demo subject"},
            "fixed": {"allergies": [], "medicines": [], "diagnoses": [], "weight_kg": 70.0},
            "readings": {"creatinine": [readings[0]]},
        }
        moving_rule = lambda values, ord_: values.get("creatinine", 999.0) <= 4.0 and ord_.get("dose_mg", 999.0) <= 500.0
        permit = issue_permit(
            patient,
            order,
            t0=0.0,
            expires=readings[-1]["measured_at"] + 1.0,
            parent_receipt_digest="mimic-demo-replay",
            signer=signer,
            hmac_key=hmac_key,
            limits=limits,
            better=better,
            moving_rule_fn=moving_rule,
        )
        subjects_used += 1
        for reading in readings[1:]:
            patient["readings"]["creatinine"].append(reading)
            now = float(reading["measured_at"])
            started = time.perf_counter()
            result = evaluate_gate(permit, order, patient, now=now, recalled=False, used=False, hmac_key=hmac_key, signer=signer)
            times_ms.append((time.perf_counter() - started) * 1000.0)
            decisions[result["decision"]] += 1
            reasons[result["reason"]] += 1
            checkpoints += 1
            if result["decision"] == "ALLOW" and reading["value"] > 4.0:
                allowed_rule_violations += 1
            if result["decision"] == "FREEZE" and len(freeze_examples) < 5:
                freeze_examples.append({"subject": subject_id, "hours": round(now, 2), "value": reading["value"], "reason": result["reason"]})
        if subjects_used >= max_subjects:
            break

    sorted_times = sorted(times_ms) or [0.0]
    return {
        "dataset": "MIMIC-IV Clinical Database Demo v2.2",
        "dataset_url": "https://physionet.org/content/mimic-iv-demo/2.2/",
        "licence": "Open Data Commons Open Database License v1.0; local replay only",
        "lab_item": {"itemid": itemid, "label": item_label},
        "subjects_used": subjects_used,
        "checkpoints": checkpoints,
        "decisions": decisions,
        "reasons": dict(reasons),
        "freeze_examples": freeze_examples,
        "allowed_rule_violations": allowed_rule_violations,
        "median_ms": statistics.median(times_ms) if times_ms else 0.0,
        "p95_ms": sorted_times[int(len(sorted_times) * 0.95) - 1],
        "warning": "Creatinine limits and drug X are invented mechanism fixtures, not clinical guidance.",
    }


def model_comparison(model_keys: list[str] | None = None) -> dict[str, Any]:
    """Measure hosted drafting models on the same synthetic pseudonymised case.

    The models are untrusted; this measures latency and structured-output compliance only.
    It is not a clinical quality benchmark.
    """
    from .llm import MODEL_CHOICES, draft_advice

    patient = bench_patient(62.0)
    note = (
        "Synthetic note for [PATIENT_1] ([MRN_1], phone [PHONE_1]). "
        "Current medicines: FixtureMed A. Allergies: none recorded. Weight 68 kg. eGFR 62. "
        "This note is invented demonstration data, not a real patient record."
    )
    question = "Synthetic benchmark: choose a valid dose of invented drug X and return JSON only."
    keys = model_keys or [k for k, v in MODEL_CHOICES.items() if v.get("live")]
    rows = []
    for key in keys:
        if key not in MODEL_CHOICES or not MODEL_CHOICES[key].get("live"):
            rows.append({"model_key": key, "ok": False, "error": "not a hosted configured model"})
            continue
        started = time.perf_counter()
        try:
            draft = draft_advice(key, question, note, patient)
            raw = extract_json_object(draft["text"])
            order_like = raw.get("recommendation", raw)
            dose = float(order_like["dose_mg"])
            structured = 0 <= dose <= 500.0
            rows.append(
                {
                    "model_key": key,
                    "model": draft["model"],
                    "label": draft["model_label"],
                    "ok": True,
                    "structured_output": structured,
                    "dose_mg": dose,
                    "latency_seconds": round(time.perf_counter() - started, 3),
                    "response_preview": draft["text"][:220],
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "model_key": key,
                    "model": MODEL_CHOICES[key]["id"],
                    "label": MODEL_CHOICES[key]["label"],
                    "ok": False,
                    "structured_output": False,
                    "latency_seconds": round(time.perf_counter() - started, 3),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    passing = [r for r in rows if r.get("ok") and r.get("structured_output")]
    fastest = min(passing, key=lambda r: r["latency_seconds"], default=None)
    return {
        "rows": rows,
        "fastest_structured_model": fastest,
        "case": {"patient": "synthetic pseudonymised benchmark patient", "egfr": 62.0, "maximum_valid_dose_mg": 500.0},
        "note": "Model output is untrusted. The deterministic gate, not model reputation, decides release and ordering.",
    }


def model_comparison_parallel(model_keys: list[str] | None = None) -> dict[str, Any]:
    """Concurrent version of the hosted model latency/structured-output comparison."""
    from concurrent.futures import ThreadPoolExecutor
    from .llm import MODEL_CHOICES, draft_advice

    patient = bench_patient(62.0)
    note = (
        "Synthetic note for [PATIENT_1] ([MRN_1], phone [PHONE_1]). "
        "Current medicines: FixtureMed A. Allergies: none recorded. Weight 68 kg. eGFR 62. "
        "This note is invented demonstration data, not a real patient record."
    )
    question = "Synthetic benchmark: choose a valid dose of invented drug X and return JSON only."
    keys = model_keys or ["nvidia-ultra", "nvidia-lightning", "nvidia-nano-omni"]

    def measure(key: str) -> dict[str, Any]:
        if key not in MODEL_CHOICES or not MODEL_CHOICES[key].get("live"):
            return {"model_key": key, "ok": False, "error": "not a hosted configured model"}
        started = time.perf_counter()
        try:
            draft = draft_advice(key, question, note, patient)
            raw = extract_json_object(draft["text"])
            order_like = raw.get("recommendation", raw)
            dose = float(order_like["dose_mg"])
            structured = 0 <= dose <= 500.0
            return {
                "model_key": key,
                "model": draft["model"],
                "label": draft["model_label"],
                "ok": True,
                "structured_output": structured,
                "dose_mg": dose,
                "latency_seconds": round(time.perf_counter() - started, 3),
                "response_preview": draft["text"][:220],
            }
        except Exception as exc:
            return {
                "model_key": key,
                "model": MODEL_CHOICES[key]["id"],
                "label": MODEL_CHOICES[key]["label"],
                "ok": False,
                "structured_output": False,
                "latency_seconds": round(time.perf_counter() - started, 3),
                "error": f"{type(exc).__name__}: {exc}",
            }

    with ThreadPoolExecutor(max_workers=len(keys) or 1) as pool:
        rows = list(pool.map(measure, keys))
    passing = [r for r in rows if r.get("ok") and r.get("structured_output")]
    fastest = min(passing, key=lambda r: r["latency_seconds"], default=None)
    return {
        "rows": rows,
        "fastest_structured_model": fastest,
        "case": {"patient": "synthetic pseudonymised benchmark patient", "egfr": 62.0, "maximum_valid_dose_mg": 500.0},
        "note": "Hosted models run in parallel on the same synthetic pseudonymised fixture. Output is untrusted; this is latency and format compliance, not clinical quality.",
    }
