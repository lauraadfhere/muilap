"""MIMIC-IV demo real-data replay for metformin/eGFR prototype validation.

The dataset and metformin/eGFR threshold are real; the permit expiry, six-hour check offset,
envelope upper bound and rate limit are prototype assumptions awaiting clinician-approved sources.
"""
from __future__ import annotations

import copy
import statistics
import time
import urllib.error
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from .benchmarks import _csv_rows, _download_if_missing, _parse_time
from .core.crypto import ReceiptSigner, random_token
from .core.gate import evaluate_gate, issue_permit
from .rule_sources import metformin_label_evidence

EGFR_LIMITS = {"egfr": {"min": 30.0, "max": 120.0, "max_per_hour": 1.0, "unit": "mL/min/1.73m2"}}
EGFR_BETTER = {"egfr": "higher"}
CHECK_HOURS_BEFORE_ORDER = 6.0
PERMIT_EXPIRY_HOURS = 24.0


def ckd_epi_2021(scr_mg_dl: float, age: float, female: bool) -> float:
    kappa = 0.7 if female else 0.9
    alpha = -0.241 if female else -0.302
    sex_factor = 1.012 if female else 1.0
    ratio = scr_mg_dl / kappa
    return 142.0 * min(ratio, 1.0) ** alpha * max(ratio, 1.0) ** -1.200 * (0.9938 ** age) * sex_factor


def _parse_float(text: Any) -> float | None:
    try:
        if text in (None, ""):
            return None
        return float(text)
    except Exception:
        return None


def _hours(later: datetime, base: datetime) -> float:
    return (later - base).total_seconds() / 3600.0


def _metformin_order(row: dict[str, str]) -> dict[str, Any]:
    dose = _parse_float(row.get("dose_val_rx"))
    frequency = _parse_float(row.get("doses_per_24_hrs"))
    return {
        "drug": "metformin",
        "dose_mg": dose,
        "dose_unit": row.get("dose_unit_rx") or None,
        "route": (row.get("route") or "unknown").lower(),
        "per_day": frequency,
        "source": "MIMIC-IV demo prescriptions",
        "hadm_id": row.get("hadm_id"),
        "pharmacy_id": row.get("pharmacy_id"),
    }


def _passing_fixed_rule(patient: dict[str, Any], order: dict[str, Any]) -> tuple[bool, list[str]]:
    dose = order.get("dose_mg")
    if dose is None or float(dose) <= 0:
        return False, ["real prescription row has no positive dose"]
    return True, []


def _metformin_moving_rule(values: dict[str, float], order: dict[str, Any]) -> bool:
    return values.get("egfr", 0.0) >= 30.0


def _load_mimic_tables() -> tuple[dict[str, dict[str, str]], list[dict[str, str]], list[dict[str, str]]]:
    patients_path = _download_if_missing("patients.csv.gz")
    labevents_path = _download_if_missing("labevents.csv.gz")
    prescriptions_path = _download_if_missing("prescriptions.csv.gz")
    d_labitems_path = _download_if_missing("d_labitems.csv.gz")

    patients = {row["subject_id"]: row for row in _csv_rows(patients_path)}
    creatinine_ids = {
        row["itemid"]: row["label"]
        for row in _csv_rows(d_labitems_path)
        if row.get("itemid") == "50912" or (row.get("label") == "Creatinine" and row.get("fluid") == "Blood")
    }
    labs = [row for row in _csv_rows(labevents_path) if row.get("itemid") in creatinine_ids and row.get("valuenum")]
    prescriptions = [row for row in _csv_rows(prescriptions_path) if "metformin" in row.get("drug", "").lower()]
    return patients, labs, prescriptions


def _events_for_subject(subject_id: str, patient_row: dict[str, str], lab_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    female = patient_row.get("gender") == "F"
    anchor_age = float(patient_row.get("anchor_age") or 0)
    anchor_year = int(patient_row.get("anchor_year") or 0)
    events = []
    for row in lab_rows:
        try:
            chart = _parse_time(row["charttime"])
            store = _parse_time(row["storetime"]) if row.get("storetime") else chart
            scr = float(row["valuenum"])
            age = max(18.0, anchor_age + (chart.year - anchor_year))
            events.append(
                {
                    "subject_id": subject_id,
                    "hadm_id": row.get("hadm_id"),
                    "chart": chart,
                    "store": store,
                    "scr": scr,
                    "egfr": ckd_epi_2021(scr, age, female),
                }
            )
        except Exception:
            continue
    return sorted(events, key=lambda x: (x["chart"], x["store"]))


def _relative_events(events: list[dict[str, Any]], base: datetime, cutoff: datetime) -> list[dict[str, Any]]:
    rows = []
    for event in events:
        if event["store"] <= cutoff:
            rows.append(
                {
                    "measured_at": _hours(event["chart"], base),
                    "filed_at": _hours(event["store"], base),
                    "value": round(event["egfr"], 3),
                    "unit": "mL/min/1.73m2",
                    "source_creatinine_mg_dl": event["scr"],
                }
            )
    return sorted(rows, key=lambda x: (x["filed_at"], x["measured_at"]))


def _patient_shell(subject_id: str, readings: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "pid": f"MIMIC-DEMO-{subject_id}",
        "version": 1,
        "identity": {"name": "deidentified public demo subject"},
        "fixed": {"allergies": [], "medicines": [], "diagnoses": [], "weight_kg": None},
        "readings": {"egfr": readings},
    }


def _latest_egfr(rows: list[dict[str, Any]], now: float) -> float | None:
    eligible = [r for r in rows if float(r["measured_at"]) <= now]
    if not eligible:
        return None
    return float(max(eligible, key=lambda r: (r["measured_at"], r["filed_at"]))["value"])


def mimic_metformin_replay(max_cases: int = 30) -> dict[str, Any]:
    patients, labs, prescriptions = _load_mimic_tables()
    labs_by_subject: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in labs:
        labs_by_subject[row["subject_id"]].append(row)

    signer = ReceiptSigner(key_id="mimic-metformin-replay")
    hmac_key = random_token(32).encode("ascii")
    methods = ("noGate", "anyChangeBlocks", "rerunRulesAtSigning", "muilapEnvelopeGate")
    method_scores = {m: {"unsafe_allow": 0, "needless_stop": 0, "allow": 0, "stop": 0} for m in methods}
    injected = {
        "altered_order": {"expected": "HOLD", "correct": 0, "of": 0},
        "forged_permit": {"expected": "FREEZE", "correct": 0, "of": 0},
        "replayed_permit": {"expected": "FREEZE", "correct": 0, "of": 0},
        "expired_permit": {"expected": "FREEZE", "correct": 0, "of": 0},
        "late_result": {"expected": "FREEZE", "correct": 0, "of": 0},
        "fast_change": {"expected": "FREEZE", "correct": 0, "of": 0},
    }
    cases = []
    skipped = defaultdict(int)
    gate_times_ms: list[float] = []
    decision_counts = {"ALLOW": 0, "HOLD": 0, "FREEZE": 0}
    natural_reasons: dict[str, int] = defaultdict(int)

    seen_subjects = set()
    for rx in sorted(prescriptions, key=lambda r: (r["subject_id"], r.get("starttime") or "")):
        subject = rx["subject_id"]
        if subject in seen_subjects or subject not in patients:
            continue
        try:
            order_time = _parse_time(rx["starttime"])
        except Exception:
            skipped["missing_order_time"] += 1
            continue
        check_time = order_time - timedelta(hours=CHECK_HOURS_BEFORE_ORDER)
        subject_labs = labs_by_subject.get(subject, [])
        admission_labs = [r for r in subject_labs if r.get("hadm_id") == rx.get("hadm_id")]
        chosen_labs = admission_labs if admission_labs else subject_labs
        events = _events_for_subject(subject, patients[subject], chosen_labs)
        baseline_rows = _relative_events(events, check_time, check_time)
        if not baseline_rows:
            skipped["no_egfr_before_check"] += 1
            continue
        order_rows = _relative_events(events, check_time, order_time)
        order = _metformin_order(rx)
        if order["dose_mg"] is None:
            skipped["missing_dose"] += 1
            continue

        base_patient = _patient_shell(subject, baseline_rows)
        order_patient = _patient_shell(subject, order_rows)
        try:
            permit = issue_permit(
                base_patient,
                order,
                t0=0.0,
                expires=PERMIT_EXPIRY_HOURS,
                parent_receipt_digest="mimic-real-metformin-replay",
                signer=signer,
                hmac_key=hmac_key,
                limits=EGFR_LIMITS,
                better=EGFR_BETTER,
                fixed_rule_fn=_passing_fixed_rule,
                moving_rule_fn=_metformin_moving_rule,
            )
        except ValueError as exc:
            skipped[f"issue_rejected: {str(exc).split(':')[0]}"] += 1
            continue

        now = CHECK_HOURS_BEFORE_ORDER
        started = time.perf_counter()
        gate_result = evaluate_gate(
            permit,
            order,
            order_patient,
            now=now,
            recalled=False,
            used=False,
            hmac_key=hmac_key,
            signer=signer,
        )
        gate_times_ms.append((time.perf_counter() - started) * 1000.0)
        latest = _latest_egfr(order_patient["readings"]["egfr"], now)
        rule_passes = latest is not None and latest >= 30.0
        new_or_changed_rows = [r for r in order_rows if float(r["filed_at"]) > 0.0]
        outputs = {
            "noGate": "ALLOW",
            "anyChangeBlocks": "FREEZE" if new_or_changed_rows else "ALLOW",
            "rerunRulesAtSigning": "ALLOW" if rule_passes else "FREEZE",
            "muilapEnvelopeGate": gate_result["decision"],
        }
        for method, output in outputs.items():
            stop = output != "ALLOW"
            method_scores[method]["allow" if not stop else "stop"] += 1
            method_scores[method]["unsafe_allow"] += int((not stop) and not rule_passes)
            method_scores[method]["needless_stop"] += int(stop and rule_passes)

        decision_counts[gate_result["decision"]] += 1
        natural_reasons[gate_result["reason"]] += 1

        clean_patient = copy.deepcopy(base_patient)
        injected_tests = {
            "altered_order": evaluate_gate(permit, {**order, "dose_mg": float(order["dose_mg"]) + 500.0}, clean_patient, now=0.1, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
            "forged_permit": evaluate_gate({**copy.deepcopy(permit), "body": {**copy.deepcopy(permit["body"]), "expires": 999.0}}, order, clean_patient, now=0.1, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
            "replayed_permit": evaluate_gate(permit, order, clean_patient, now=0.1, recalled=False, used=True, hmac_key=hmac_key, signer=signer),
            "expired_permit": evaluate_gate(permit, order, clean_patient, now=PERMIT_EXPIRY_HOURS + 1.0, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
        }
        late_patient = copy.deepcopy(base_patient)
        late_patient["readings"]["egfr"].append({"measured_at": -1.0, "filed_at": 2.0, "value": 20.0, "unit": "mL/min/1.73m2"})
        injected_tests["late_result"] = evaluate_gate(permit, order, late_patient, now=now, recalled=False, used=False, hmac_key=hmac_key, signer=signer)
        fast_patient = copy.deepcopy(base_patient)
        start_value = float(permit["body"]["start"]["egfr"])
        fast_patient["readings"]["egfr"].append({"measured_at": now, "filed_at": now, "value": start_value - 20.0, "unit": "mL/min/1.73m2"})
        injected_tests["fast_change"] = evaluate_gate(permit, order, fast_patient, now=now, recalled=False, used=False, hmac_key=hmac_key, signer=signer)
        for name, result in injected_tests.items():
            injected[name]["of"] += 1
            injected[name]["correct"] += int(result["decision"] == injected[name]["expected"])

        cases.append(
            {
                "subject_id": subject,
                "hadm_id": rx.get("hadm_id"),
                "order_time": rx.get("starttime"),
                "drug": rx.get("drug"),
                "dose_mg": order["dose_mg"],
                "baseline_egfr": round(float(permit["body"]["start"]["egfr"]), 2),
                "latest_egfr_at_order": round(latest, 2) if latest is not None else None,
                "new_results_before_order": len(new_or_changed_rows),
                "decision": gate_result["decision"],
                "reason": gate_result["reason"],
                "rule_passes_at_order": rule_passes,
            }
        )
        seen_subjects.add(subject)
        if len(cases) >= max_cases:
            break

    sorted_times = sorted(gate_times_ms) or [0.0]
    return {
        "dataset": "MIMIC-IV Clinical Database Demo v2.2",
        "dataset_url": "https://physionet.org/content/mimic-iv-demo/2.2/",
        "licence": "Open Data Commons Open Database License v1.0",
        "citation": "Johnson et al. (2023), doi:10.13026/dp1f-ex47",
        "rule_source": "Metformin kidney-function threshold represented as eGFR >= 30; clinician-approved label wording still required before any non-demo use.",
        "rule_evidence": metformin_label_evidence(),
        "prototype_assumptions": {
            "check_hours_before_order": CHECK_HOURS_BEFORE_ORDER,
            "permit_expiry_hours": PERMIT_EXPIRY_HOURS,
            "egfr_envelope": EGFR_LIMITS["egfr"],
            "allergies": "not available in MIMIC-IV demo; reported as a limitation",
        },
        "metformin_prescription_rows": len(prescriptions),
        "metformin_subjects": len({r["subject_id"] for r in prescriptions}),
        "cases_used": len(cases),
        "skipped": dict(skipped),
        "natural_decision_counts": decision_counts,
        "natural_reasons": dict(natural_reasons),
        "method_scores": method_scores,
        "injected_faults": injected,
        "cases": cases,
        "latency": {
            "median_ms": statistics.median(gate_times_ms) if gate_times_ms else 0.0,
            "p95_ms": sorted_times[int(len(sorted_times) * 0.95) - 1],
            "min_ms": min(gate_times_ms) if gate_times_ms else 0.0,
            "max_ms": max(gate_times_ms) if gate_times_ms else 0.0,
        },
        "measurement_note": "Natural events and injected faults are reported separately. Unsafe/needless counts use the same metformin eGFR rule as an oracle, so they measure mechanism fidelity rather than clinical benefit.",
    }


def real_case_catalog() -> dict[str, Any]:
    """List validated real MIMIC demo metformin cases for interactive selection."""
    replay = mimic_metformin_replay()
    return {
        "dataset": replay["dataset"],
        "dataset_url": replay["dataset_url"],
        "cases": [
            {
                "case_id": f"{case['subject_id']}:{case['hadm_id']}",
                "subject_id": case["subject_id"],
                "hadm_id": case["hadm_id"],
                "order_time": case["order_time"],
                "drug": case["drug"],
                "dose_mg": case["dose_mg"],
                "baseline_egfr": case["baseline_egfr"],
                "decision": case["decision"],
                "reason": case["reason"],
            }
            for case in replay["cases"]
        ],
        "model_note": "No real MIMIC record is sent to a hosted model in this prototype. The order gate itself uses no model; hosted model comparison uses a synthetic pseudonymised fixture.",
    }


def validate_real_case(case_id: str) -> dict[str, Any]:
    """Build and validate one real metformin case with signed artifacts and injected faults."""
    try:
        subject_id, hadm_id = case_id.split(":", 1)
    except ValueError:
        raise KeyError("case id must have the form subject:hadm") from None

    patients, labs, prescriptions = _load_mimic_tables()
    rx = next(
        (
            row
            for row in sorted(prescriptions, key=lambda r: r.get("starttime") or "")
            if row["subject_id"] == subject_id and row.get("hadm_id") == hadm_id
        ),
        None,
    )
    if rx is None or subject_id not in patients:
        raise KeyError(f"unknown real case {case_id}")

    labs_by_subject = [row for row in labs if row["subject_id"] == subject_id]
    admission_labs = [row for row in labs_by_subject if row.get("hadm_id") == hadm_id]
    chosen_labs = admission_labs if admission_labs else labs_by_subject
    events = _events_for_subject(subject_id, patients[subject_id], chosen_labs)
    order_time = _parse_time(rx["starttime"])
    check_time = order_time - timedelta(hours=CHECK_HOURS_BEFORE_ORDER)
    baseline_rows = _relative_events(events, check_time, check_time)
    order_rows = _relative_events(events, check_time, order_time)
    if not baseline_rows:
        raise ValueError("this real case has no eGFR value filed before the check time")

    order = _metformin_order(rx)
    base_patient = _patient_shell(subject_id, baseline_rows)
    order_patient = _patient_shell(subject_id, order_rows)
    signer = ReceiptSigner(key_id="interactive-real-case")
    hmac_key = random_token(32).encode("ascii")
    permit = issue_permit(
        base_patient,
        order,
        t0=0.0,
        expires=PERMIT_EXPIRY_HOURS,
        parent_receipt_digest="interactive-real-case-receipt",
        signer=signer,
        hmac_key=hmac_key,
        limits=EGFR_LIMITS,
        better=EGFR_BETTER,
        fixed_rule_fn=_passing_fixed_rule,
        moving_rule_fn=_metformin_moving_rule,
    )
    now = CHECK_HOURS_BEFORE_ORDER
    natural = evaluate_gate(
        permit,
        order,
        order_patient,
        now=now,
        recalled=False,
        used=False,
        hmac_key=hmac_key,
        signer=signer,
    )

    clean_patient = copy.deepcopy(base_patient)
    altered_order = {**order, "dose_mg": float(order["dose_mg"]) + 500.0}
    forged = copy.deepcopy(permit)
    forged["body"] = {**forged["body"], "expires": 999.0}
    late_patient = copy.deepcopy(base_patient)
    late_patient["readings"]["egfr"].append({"measured_at": -1.0, "filed_at": 2.0, "value": 20.0, "unit": "mL/min/1.73m2"})
    fast_patient = copy.deepcopy(base_patient)
    start_value = float(permit["body"]["start"]["egfr"])
    fast_patient["readings"]["egfr"].append({"measured_at": now, "filed_at": now, "value": start_value - 20.0, "unit": "mL/min/1.73m2"})
    injected = {
        "altered_order": {
            "expected": "HOLD",
            "result": evaluate_gate(permit, altered_order, clean_patient, now=0.1, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
        },
        "forged_permit": {
            "expected": "FREEZE",
            "result": evaluate_gate(forged, order, clean_patient, now=0.1, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
        },
        "replayed_permit": {
            "expected": "FREEZE",
            "result": evaluate_gate(permit, order, clean_patient, now=0.1, recalled=False, used=True, hmac_key=hmac_key, signer=signer),
        },
        "expired_permit": {
            "expected": "FREEZE",
            "result": evaluate_gate(permit, order, clean_patient, now=PERMIT_EXPIRY_HOURS + 1.0, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
        },
        "late_result": {
            "expected": "FREEZE",
            "result": evaluate_gate(permit, order, late_patient, now=now, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
        },
        "fast_change": {
            "expected": "FREEZE",
            "result": evaluate_gate(permit, order, fast_patient, now=now, recalled=False, used=False, hmac_key=hmac_key, signer=signer),
        },
    }
    for row in injected.values():
        row["passed"] = row["result"]["decision"] == row["expected"]

    latest = _latest_egfr(order_patient["readings"]["egfr"], now)
    return {
        "case": {
            "case_id": case_id,
            "subject_id": subject_id,
            "hadm_id": hadm_id,
            "drug": rx.get("drug"),
            "order_time": rx.get("starttime"),
            "order": order,
            "baseline_egfr": round(float(permit["body"]["start"]["egfr"]), 2),
            "latest_egfr_at_order": round(latest, 2) if latest is not None else None,
            "rule_passes_at_order": latest is not None and latest >= 30.0,
        },
        "dataset": {
            "name": "MIMIC-IV Clinical Database Demo v2.2",
            "url": "https://physionet.org/content/mimic-iv-demo/2.2/",
            "licence": "ODbL 1.0",
        },
        "rule_evidence": metformin_label_evidence(),
        "prototype_assumptions": {
            "check_hours_before_order": CHECK_HOURS_BEFORE_ORDER,
            "permit_expiry_hours": PERMIT_EXPIRY_HOURS,
            "egfr_envelope": EGFR_LIMITS["egfr"],
        },
        "timeline": order_rows,
        "permit": permit,
        "natural_result": natural,
        "injected_results": injected,
        "model_note": "No model is needed or used for this real-order validation. This prevents real public patient data from being sent to hosted APIs; hosted model comparison remains available on synthetic pseudonymised fixtures.",
    }
