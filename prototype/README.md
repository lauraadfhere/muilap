# MUILAP Guard prototype

A local Python/FastAPI prototype of **order-bound validity-envelope receipts** for medication advice. It demonstrates the theory in `MUILAP_Guard_report_v4.docx` with a browser interface, signed artifacts, deterministic gate decisions, public-data replay, benchmarks and exportable evidence.

> Research prototype only. It is not a medical device, has not been clinically evaluated, and must not be used for real patient care.

## Quick start

```bash
cd prototype
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. No login is required.

Optional NVIDIA drafting models:

```powershell
$env:NVIDIA_API_KEY="your_key"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Do not commit the key. If a key has been pasted into chat or another shared place, rotate it.

## Pages

| Page | Purpose |
|---|---|
| `/` | Smart validation setup, real-case selector, synthetic vault/receipt workflow, linked order gate, recalls and audit |
| `/concept` | Interactive 3D architecture concept with measured real-data evidence |
| `/charts` | Charts generated from the latest benchmark snapshot |
| `/data` | Dataset URLs, licences, download links, local ZIP download, SHA-256 validation |
| `/benchmarks` | Runnable validation bench for real replay, faults, oracle, dependency, concurrency, audit and models |

## Real-data validation

The primary real-data benchmark uses:

- [MIMIC-IV Clinical Database Demo v2.2](https://physionet.org/content/mimic-iv-demo/2.2/) — open public demo, ODbL licence
- [Direct full ZIP](https://physionet.org/static/published-projects/mimic-iv-demo/mimic-iv-clinical-database-demo-2.2.zip)
- PhysioNet member files under `https://physionet.org/files/mimic-iv-demo/2.2/hosp/`
- [openFDA drug labels](https://open.fda.gov/apis/drug/label/download/) for metformin label evidence

The replay uses real de-identified patients, serum creatinine item `50912`, measurement time (`charttime`), filing time (`storetime`), age/sex from `patients`, real metformin rows from `prescriptions`, and the CKD-EPI 2021 equation. MIMIC has no allergy table; this limitation is reported.

The metformin eGFR-30 rule threshold is real label evidence, but permit expiry, envelope width, check offset and rate limits remain prototype assumptions until clinicians approve sources for them.

## Run all benchmarks

```bash
cd prototype
python benchmark_lab/run_benchmarks.py --n 200 --seed 42
```

Canonical outputs are written to:

```text
prototype/ResultsBenchmarks/
  latest.json
  muilap_benchmarks_<timestamp>.json
  metformin_cases_latest.csv
  metformin_cases_<timestamp>.csv
  README.md
  real_decision_counts.svg
  real_gate_latency_ms.svg
  real_egfr_movement.svg
  injected_fault_detection.svg
  synthetic_method_unsafe_allows.svg
```

`benchmark_lab/results/latest.json` is kept as a compatibility mirror.

## Tests

```bash
cd prototype
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Current verification includes every major FREEZE branch, HOLD, ALLOW, replay, late results, unlisted readings, version changes, atomic single use, audit integrity, scenario matrix smoke tests and MIMIC replay smoke tests when the files are present.

## NVIDIA model role

The order gate uses **no model**. Hosted NVIDIA models only draft synthetic pseudonymised advice or provide latency/structured-output comparisons. Real MIMIC records are not sent to hosted APIs by this prototype.

Configured model choices include Nemotron Lightning, Ultra, Nano Omni and Bolt. Availability depends on the key and NVIDIA endpoint inventory. The fastest structurally correct model in a measured comparison is reported by the benchmark page; that is a latency/compliance result, not a clinical quality result.

## Theory alignment

Read `THEORY_TRACEABILITY.md` for the concept-by-concept comparison with the report, including implemented evidence and remaining gaps.

## Important limitations

- No clinical validation and no clinical claims.
- SQLite demonstrates atomic single use locally; production systems need equivalent transactions in the real record/order systems.
- Demo keys are process-local. Production needs KMS/HSM key isolation and rotation.
- PHI detection here is a demonstration, not a validated multilingual detector.
- Audit is hash-chained but not externally anchored.
- No login exists by request for the local prototype; production requires strong access control.
