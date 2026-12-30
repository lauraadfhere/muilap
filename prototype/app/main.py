"""FastAPI entry point for the MUILAP Guard prototype."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import benchmarks, db, services
from .mimic_real import mimic_metformin_replay, real_case_catalog, validate_real_case
from .llm import MODEL_CHOICES, available_nvidia_models
from . import datasets
from .rule_sources import metformin_label_evidence

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"

db.seed_if_empty()

app = FastAPI(
    title="MUILAP Guard Prototype",
    description="Research prototype for order-bound envelope receipts. Synthetic/public demo data only.",
    version="0.1.0",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class AdviceRequest(BaseModel):
    patient_id: str = "SYN-P1"
    question: str = "For this synthetic patient, what dose of invented drug X should be ordered?"
    model_key: str = "local"
    t0: float = 0.0


class OrderCheckRequest(BaseModel):
    permit_id: str
    order: dict[str, Any]
    now: float = 6.0
    override_reason: str | None = None


class RecordChangeRequest(BaseModel):
    patient_id: str = "SYN-P1"
    change_type: str = Field(default="safe_egfr")
    at: float = 6.0
    value: float | None = None


class RecallRequest(BaseModel):
    permit_id: str
    reason: str = "manual clinician recall"
    now: float = 6.0


class RecallAckRequest(BaseModel):
    recall_id: str
    now: float = 7.0


class BenchmarkRequest(BaseModel):
    n: int = 200
    seed: int = 42


class DatasetDownloadRequest(BaseModel):
    include_zip: bool = False


class RealCaseValidateRequest(BaseModel):
    case_id: str


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/concept", include_in_schema=False)
def concept() -> FileResponse:
    return FileResponse(STATIC_DIR / "concept.html")


@app.get("/charts", include_in_schema=False)
def charts() -> FileResponse:
    return FileResponse(STATIC_DIR / "charts.html")


@app.get("/data", include_in_schema=False)
def data_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "data.html")


@app.get("/benchmarks", include_in_schema=False)
def benchmarks_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "benchmarks.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "synthetic_only": True,
        "database": str(db.DB_PATH),
        "nvidia_key_configured": bool(os.environ.get("NVIDIA_API_KEY")),
        "audit": db.verify_audit(),
    }


@app.get("/api/models")
def models() -> dict[str, Any]:
    availability = available_nvidia_models()
    configured = []
    for key, choice in MODEL_CHOICES.items():
        configured.append(
            {
                "key": key,
                **choice,
                "visible_to_key": choice["id"] in availability["ids"] if choice.get("live") else None,
            }
        )
    return {
        "configured_choices": configured,
        "nvidia_visible_count": len(availability["ids"]),
        "nvidia_error": availability["error"],
        "nvidia_ids": availability["ids"],
        "note": "The order gate uses no model; hosted models only draft synthetic advice.",
    }


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    return services.state()


@app.post("/api/reset")
def reset() -> dict[str, Any]:
    return services.reset_demo()


@app.post("/api/advice")
def advice(request: AdviceRequest) -> dict[str, Any]:
    try:
        return services.generate_advice(request.patient_id, request.question, request.model_key, t0=request.t0)
    except services.BlockedAdvice as exc:
        raise HTTPException(status_code=422, detail={"reason": exc.reason, "detail": exc.detail}) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}") from exc


@app.post("/api/orders/check")
def check_order(request: OrderCheckRequest) -> dict[str, Any]:
    try:
        return services.check_order(
            request.permit_id,
            request.order,
            now=request.now,
            override_reason=request.override_reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}") from exc


@app.post("/api/patients/change")
def change_record(request: RecordChangeRequest) -> dict[str, Any]:
    try:
        return services.apply_record_change(
            request.patient_id,
            request.change_type,
            at=request.at,
            value=request.value,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}") from exc


@app.post("/api/recalls/manual")
def manual_recall(request: RecallRequest) -> dict[str, Any]:
    try:
        return services.manual_recall(request.permit_id, request.reason, now=request.now)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/recalls/ack")
def acknowledge_recall(request: RecallAckRequest) -> dict[str, Any]:
    try:
        return services.acknowledge_recall(request.recall_id, now=request.now)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/audit/verify")
def verify_audit() -> dict[str, Any]:
    return db.verify_audit()


@app.get("/api/real-cases")
def real_cases() -> dict[str, Any]:
    try:
        return real_case_catalog()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"real case catalogue failed: {type(exc).__name__}: {exc}") from exc


@app.post("/api/real-cases/validate")
def validate_case(request: RealCaseValidateRequest) -> dict[str, Any]:
    try:
        return validate_real_case(request.case_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}") from exc


@app.get("/api/rule-source/metformin")
def metformin_rule_source() -> dict[str, Any]:
    return metformin_label_evidence()


@app.get("/api/datasets")
def dataset_catalog() -> dict[str, Any]:
    try:
        return datasets.dataset_catalog()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"dataset validation failed: {type(exc).__name__}: {exc}") from exc


@app.post("/api/datasets/download")
def download_datasets(request: DatasetDownloadRequest) -> dict[str, Any]:
    try:
        return datasets.download_mimic(include_zip=request.include_zip)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"dataset download failed: {type(exc).__name__}: {exc}") from exc


@app.get("/api/datasets/file/mimic-zip", include_in_schema=False)
def download_local_mimic_zip() -> FileResponse:
    path = datasets.MIMIC_DIR / datasets.MIMIC_ZIP_NAME
    if not path.exists():
        raise HTTPException(status_code=404, detail="MIMIC demo ZIP has not been downloaded locally")
    return FileResponse(path, media_type="application/zip", filename=datasets.MIMIC_ZIP_NAME)


@app.get("/api/benchmarks/latest")
def latest_benchmarks() -> dict[str, Any]:
    path = BASE_DIR / "ResultsBenchmarks" / "latest.json"
    if not path.exists():
        path = BASE_DIR / "benchmark_lab" / "results" / "latest.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No benchmark snapshot exists yet; run prototype/benchmark_lab/run_benchmarks.py")
    return json.loads(path.read_text(encoding="utf-8"))


@app.post("/api/benchmarks/run-snapshot")
def run_benchmark_snapshot() -> dict[str, Any]:
    script = BASE_DIR / "benchmark_lab" / "run_benchmarks.py"
    completed = subprocess.run(
        [sys.executable, str(script), "--n", "100", "--seed", "42"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if completed.returncode != 0:
        raise HTTPException(status_code=500, detail={"stderr": completed.stderr[-2000:], "stdout": completed.stdout[-2000:]})
    return {"ok": True, "stdout": completed.stdout, "snapshot": latest_benchmarks()}


@app.post("/api/benchmarks/scenarios")
def benchmark_scenarios(request: BenchmarkRequest) -> dict[str, Any]:
    n = max(10, min(request.n, 500))
    return benchmarks.scenario_matrix(n=n, seed=request.seed)


@app.post("/api/benchmarks/oracle")
def benchmark_oracle(request: BenchmarkRequest) -> dict[str, Any]:
    n = max(100, min(request.n, 5000))
    return benchmarks.random_oracle(n=n, seed=request.seed)


@app.post("/api/benchmarks/counterfactual")
def benchmark_counterfactual() -> dict[str, Any]:
    return benchmarks.counterfactual_dependency()


@app.post("/api/benchmarks/audit")
def benchmark_audit() -> dict[str, Any]:
    return {"live_chain": db.verify_audit(), "tamper_simulation": benchmarks.audit_tamper_simulation()}


@app.post("/api/benchmarks/concurrency")
def benchmark_concurrency() -> dict[str, Any]:
    return services.concurrent_single_use_test()


@app.post("/api/benchmarks/models")
def benchmark_models() -> dict[str, Any]:
    return benchmarks.model_comparison_parallel()


@app.post("/api/benchmarks/mimic")
def benchmark_mimic() -> dict[str, Any]:
    try:
        return mimic_metformin_replay()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"MIMIC demo replay failed: {type(exc).__name__}: {exc}") from exc


@app.post("/api/benchmarks/creatinine-probe")
def benchmark_creatinine_probe() -> dict[str, Any]:
    try:
        return benchmarks.mimic_demo_replay()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Creatinine probe failed: {type(exc).__name__}: {exc}") from exc
