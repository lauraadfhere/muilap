import copy

import pytest

from app.core.crypto import ReceiptSigner, random_token
from app.core.domain import RULE_VERSION, canonical_order
from app.core.gate import evaluate_gate, issue_permit


@pytest.fixture()
def fixture():
    signer = ReceiptSigner()
    hmac_key = random_token(32).encode("ascii")
    patient = {
        "pid": "TEST-P1",
        "version": 1,
        "identity": {"name": "Synthetic Test"},
        "fixed": {"allergies": [], "medicines": [], "diagnoses": [], "weight_kg": 70.0},
        "readings": {"egfr": [{"measured_at": 0.0, "filed_at": 0.0, "value": 62.0, "unit": "mL/min/1.73m2"}]},
    }
    order = canonical_order(500.0)
    permit = issue_permit(
        patient,
        order,
        t0=0.0,
        expires=24.0,
        parent_receipt_digest="test-receipt",
        signer=signer,
        hmac_key=hmac_key,
    )
    return signer, hmac_key, patient, order, permit


def decide(fixture, permit=None, order=None, patient=None, now=6.0, recalled=False, used=False, **kwargs):
    signer, hmac_key, base_patient, base_order, base_permit = fixture
    return evaluate_gate(
        permit or base_permit,
        order or base_order,
        patient or base_patient,
        now=now,
        recalled=recalled,
        used=used,
        hmac_key=hmac_key,
        signer=signer,
        **kwargs,
    )


def test_unchanged_order_allows(fixture):
    result = decide(fixture)
    assert result["decision"] == "ALLOW"


def test_altered_order_holds(fixture):
    result = decide(fixture, order=canonical_order(1000.0))
    assert result["decision"] == "HOLD"
    assert result["reason"] == "order differs"


def test_outside_envelope_freezes(fixture):
    _, _, patient, _, _ = fixture
    patient["readings"]["egfr"].append({"measured_at": 6.0, "filed_at": 6.0, "value": 20.0, "unit": "mL/min/1.73m2"})
    assert decide(fixture, patient=patient)["decision"] == "FREEZE"


def test_fast_change_freezes(fixture):
    _, _, patient, _, _ = fixture
    patient["readings"]["egfr"].append({"measured_at": 6.0, "filed_at": 6.0, "value": 31.0, "unit": "mL/min/1.73m2"})
    result = decide(fixture, patient=patient)
    assert result["decision"] == "FREEZE"
    assert "too fast" in result["reason"]


def test_fixed_data_change_freezes(fixture):
    _, _, patient, _, _ = fixture
    patient["fixed"]["allergies"].append("X")
    result = decide(fixture, patient=patient)
    assert result["decision"] == "FREEZE"
    assert result["reason"] == "fixed data changed"


def test_late_old_result_freezes(fixture):
    _, _, patient, _, _ = fixture
    patient["readings"]["egfr"].append({"measured_at": -1.0, "filed_at": 6.0, "value": 20.0, "unit": "mL/min/1.73m2"})
    result = decide(fixture, patient=patient)
    assert result["decision"] == "FREEZE"
    assert result["reason"] == "history changed"


def test_unlisted_reading_freezes(fixture):
    _, _, patient, _, _ = fixture
    patient["readings"]["weight"] = [{"measured_at": 6.0, "filed_at": 6.0, "value": 70.0, "unit": "kg"}]
    result = decide(fixture, patient=patient)
    assert result["decision"] == "FREEZE"
    assert result["reason"] == "unlisted value"


def test_forged_permit_freezes(fixture):
    _, _, _, _, permit = fixture
    forged = copy.deepcopy(permit)
    forged["body"]["order"]["dose_mg"] = 1000.0
    result = decide(fixture, permit=forged)
    assert result["decision"] == "FREEZE"
    assert result["reason"] == "bad signature"


def test_replayed_permit_freezes(fixture):
    result = decide(fixture, used=True)
    assert result["decision"] == "FREEZE"
    assert result["reason"] == "permit already used"


def test_rule_version_change_freezes(fixture):
    result = decide(fixture, rule_version=RULE_VERSION + "-changed")
    assert result["decision"] == "FREEZE"
    assert result["reason"] == "policy or rule version changed"


def test_expired_permit_freezes(fixture):
    result = decide(fixture, now=30.0)
    assert result["decision"] == "FREEZE"
    assert result["reason"] == "expired or wrong clock"
