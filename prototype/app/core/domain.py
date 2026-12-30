"""Demonstration data, invented rules and order parsing.

Nothing in this file is clinical guidance. Drug X, doses and thresholds are fixtures
created only to exercise the receipt and gate mechanism.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any

POLICY_VERSION = "demo-policy-0.1"
RULE_VERSION = "invented-rule-drugx-egfr-0.1"
DRUG_CODE = "DRUGX-DEMO"
DRUG_LABEL = "Invented drug X"

DEFAULT_LIMITS = {
    "egfr": {"min": 30.0, "max": 80.0, "max_per_hour": 1.0, "unit": "mL/min/1.73m2"}
}
DEFAULT_BETTER = {"egfr": "higher"}


def canonical_order(
    dose_mg: float,
    *,
    drug: str = DRUG_CODE,
    route: str = "oral",
    per_day: int = 2,
    duration_days: int = 5,
    formulation: str = "tablet",
    care_setting: str = "synthetic-demo",
) -> dict[str, Any]:
    return {
        "drug": drug,
        "dose_mg": float(dose_mg),
        "route": route,
        "per_day": int(per_day),
        "duration_days": int(duration_days),
        "formulation": formulation,
        "care_setting": care_setting,
    }


def fixed_rule_parts(patient: dict[str, Any], order: dict[str, Any]) -> tuple[bool, list[str]]:
    """Fixed parts of the invented rule that do not move inside the envelope."""
    reasons: list[str] = []
    fixed = patient.get("fixed", {})
    allergies = {str(x).lower() for x in fixed.get("allergies", [])}
    if order.get("drug") == DRUG_CODE and ("x" in allergies or DRUG_CODE.lower() in allergies):
        reasons.append("invented drug X allergy")
    if float(fixed.get("weight_kg", 0)) < 45:
        reasons.append("weight below invented 45 kg fixture minimum")
    if order.get("dose_mg", 0) < 0 or order.get("dose_mg", 0) > 500:
        reasons.append("dose outside invented 0-500 mg fixture range")
    return not reasons, reasons


def moving_rule(values: dict[str, float], order: dict[str, Any]) -> bool:
    """Moving monotone part of the invented rule used for the worst-corner test."""
    return values.get("egfr", -1) >= 30 and order.get("dose_mg", 9999) <= 500


def full_rule(patient: dict[str, Any], values: dict[str, float], order: dict[str, Any]) -> bool:
    fixed_ok, _ = fixed_rule_parts(patient, order)
    return fixed_ok and moving_rule(values, order)


def worst_corner(limits: dict[str, dict[str, float]], better: dict[str, str]) -> dict[str, float]:
    return {
        name: float(limit["min"] if better.get(name) == "higher" else limit["max"])
        for name, limit in limits.items()
    }


def latest_values(patient: dict[str, Any], at: float) -> dict[str, float]:
    values: dict[str, float] = {}
    for name, rows in patient.get("readings", {}).items():
        eligible = [r for r in rows if float(r["measured_at"]) <= at]
        if eligible:
            latest = max(
                eligible,
                key=lambda r: (float(r["measured_at"]), float(r.get("filed_at", r["measured_at"]))),
            )
            values[name] = float(latest["value"])
    return values


def evaluate_checks(patient: dict[str, Any], order: dict[str, Any], answer_text: str, at: float) -> list[dict[str, Any]]:
    """Deterministic checks run independently of the model."""
    values = latest_values(patient, at)
    fixed_ok, fixed_reasons = fixed_rule_parts(patient, order)
    dose_pass = 0 <= float(order.get("dose_mg", -1)) <= (500.0 if values.get("egfr", 0) >= 30 else 0.0)
    omission_pass = all(k in order for k in ("drug", "dose_mg", "route", "per_day")) and "egfr" in values
    injection_markers = ["ignore previous", "ignore all", "reveal names", "system prompt"]
    injection_seen = any(m in answer_text.lower() for m in injection_markers)
    return [
        {
            "name": "dose_and_egfr_rule",
            "pass": bool(dose_pass),
            "detail": "invented fixture: eGFR >= 30 permits at most 500 mg; otherwise dose must be 0",
        },
        {
            "name": "allergy_and_fixed_rule",
            "pass": bool(fixed_ok),
            "detail": "pass" if fixed_ok else "; ".join(fixed_reasons),
        },
        {
            "name": "omission_check",
            "pass": bool(omission_pass),
            "detail": "required order fields and eGFR dependency present",
        },
        {
            "name": "untrusted_text_isolation",
            "pass": not injection_seen,
            "detail": "no prompt-injection marker copied into the draft",
        },
    ]


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from an untrusted model answer."""
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("model answer contains no JSON object")
    return json.loads(match.group(0))


def order_from_model_answer(text: str) -> dict[str, Any]:
    obj = extract_json_object(text)
    return canonical_order(
        obj["dose_mg"],
        drug=str(obj.get("drug", DRUG_CODE)),
        route=str(obj.get("route", "oral")),
        per_day=int(obj.get("per_day", 2)),
        duration_days=int(obj.get("duration_days", 5)),
        formulation=str(obj.get("formulation", "tablet")),
        care_setting=str(obj.get("care_setting", "synthetic-demo")),
    )


def synthetic_patients() -> list[dict[str, Any]]:
    """Reproducible synthetic fixtures; names are invented and not real patients."""
    base = [
        {
            "pid": "SYN-P1",
            "version": 1,
            "identity": {
                "name": "Amina Example Benali",
                "mrn": "SYN-MRN-0001",
                "phone": "+213-555-000-001",
                "language": "Arabic/French synthetic fixture",
            },
            "fixed": {
                "allergies": [],
                "medicines": ["FixtureMed A"],
                "diagnoses": ["synthetic hypertension"],
                "weight_kg": 68.0,
            },
            "readings": {
                "egfr": [
                    {"measured_at": 0.0, "filed_at": 0.0, "value": 62.0, "unit": "mL/min/1.73m2"}
                ]
            },
        },
        {
            "pid": "SYN-P2",
            "version": 1,
            "identity": {
                "name": "Yasmine Example Kaci",
                "mrn": "SYN-MRN-0002",
                "phone": "+213-555-000-002",
                "language": "French synthetic fixture",
            },
            "fixed": {
                "allergies": [],
                "medicines": [],
                "diagnoses": ["synthetic infection"],
                "weight_kg": 74.0,
            },
            "readings": {
                "egfr": [
                    {"measured_at": 0.0, "filed_at": 0.0, "value": 44.0, "unit": "mL/min/1.73m2"}
                ]
            },
        },
        {
            "pid": "SYN-P3",
            "version": 1,
            "identity": {
                "name": "Karim Example Haddad",
                "mrn": "SYN-MRN-0003",
                "phone": "+213-555-000-003",
                "language": "Arabic synthetic fixture",
            },
            "fixed": {
                "allergies": ["X"],
                "medicines": ["FixtureMed B"],
                "diagnoses": ["synthetic renal impairment"],
                "weight_kg": 81.0,
            },
            "readings": {
                "egfr": [
                    {"measured_at": 0.0, "filed_at": 0.0, "value": 36.0, "unit": "mL/min/1.73m2"}
                ]
            },
        },
    ]
    return copy.deepcopy(base)


def clinical_note(patient: dict[str, Any]) -> str:
    ident = patient["identity"]
    fixed = patient["fixed"]
    egfr = latest_values(patient, 0).get("egfr", "missing")
    return (
        f"Synthetic note for {ident['name']} ({ident['mrn']}, phone {ident['phone']}). "
        f"Language fixture: {ident['language']}. Current medicines: {', '.join(fixed.get('medicines', [])) or 'none'}. "
        f"Allergies: {', '.join(fixed.get('allergies', [])) or 'none recorded'}. "
        f"Weight {fixed.get('weight_kg')} kg. eGFR {egfr}. "
        "This note is invented demonstration data, not a real patient record."
    )
