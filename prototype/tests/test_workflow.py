import os
from pathlib import Path

import pytest

from app import benchmarks, db, services


def test_local_advice_permit_and_allow():
    services.reset_demo()
    generated = services.generate_advice("SYN-P1", "Synthetic test question", "local")
    permit_id = generated["permit"]["body"]["permit_id"]
    result = services.check_order(permit_id, generated["order"], now=6.0)
    assert result["decision"] == "ALLOW"
    replay = services.check_order(permit_id, generated["order"], now=6.0)
    assert replay["decision"] == "FREEZE"
    assert replay["reason"] == "permit already used"


def test_safe_envelope_change_still_allows():
    services.reset_demo()
    generated = services.generate_advice("SYN-P1", "Synthetic test question", "local")
    services.apply_record_change("SYN-P1", "safe_egfr", at=6.0)
    result = services.check_order(generated["permit"]["body"]["permit_id"], generated["order"], now=6.0)
    assert result["decision"] == "ALLOW"


def test_fast_change_creates_recall_and_freezes():
    services.reset_demo()
    generated = services.generate_advice("SYN-P1", "Synthetic test question", "local")
    change = services.apply_record_change("SYN-P1", "fast_fall", at=6.0)
    assert len(change["recalls_created"]) == 1
    result = services.check_order(generated["permit"]["body"]["permit_id"], generated["order"], now=6.0)
    assert result["decision"] == "FREEZE"


def test_concurrent_single_use():
    services.reset_demo()
    result = services.concurrent_single_use_test()
    assert result["passed"] is True
    assert result["allow_count"] == 1
    assert result["freeze_count"] == 1


def test_audit_chain_valid_after_workflow():
    services.reset_demo()
    generated = services.generate_advice("SYN-P1", "Synthetic test question", "local")
    services.check_order(generated["permit"]["body"]["permit_id"], generated["order"], now=6.0)
    assert db.verify_audit()["ok"] is True


def test_scenario_benchmark_smoke():
    result = benchmarks.scenario_matrix(n=5, seed=1)
    assert all(row["accuracy"] == 1.0 for row in result["scenarios"].values())
    assert result["method_scores"]["envelopeGate"]["unsafe_allow"] == 0


def test_random_oracle_smoke_has_no_unsafe_allow():
    result = benchmarks.random_oracle(n=100, seed=1)
    assert result["unsafe_allows"] == 0


@pytest.mark.skipif(not Path("data/mimic-demo-2.2/labevents.csv.gz").exists(), reason="MIMIC demo files not downloaded")
def test_mimic_real_replay_smoke():
    from app.mimic_real import mimic_metformin_replay

    result = mimic_metformin_replay(max_cases=3)
    assert result["cases_used"] >= 1
    assert result["method_scores"]["muilapEnvelopeGate"]["unsafe_allow"] == 0
    assert all(row["correct"] == row["of"] for row in result["injected_faults"].values())
