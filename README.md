# MUILAP Guard research prototype

MUILAP Guard is a Python/FastAPI research prototype demonstrating signed, order-bound validity-envelope receipts for medication advice. The browser application separates untrusted model drafting from deterministic verification, signed permits, atomic single-use order checking, recalls, and hash-chained audit evidence.

> Research prototype only. It is not a medical device, has not been clinically evaluated, and must not be used for real patient care.

## Main implementation

The application lives in [`prototype/`](prototype/). Start it locally with:

```bash
cd prototype
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000>. No login is required for the local prototype.

## Documentation map

- [`prototype/README.md`](prototype/README.md) — setup, pages, tests, datasets, benchmark commands, and limitations
- [`prototype/ARCHITECTURE.md`](prototype/ARCHITECTURE.md) — implementation architecture and trust boundaries
- [`prototype/THEORY_TRACEABILITY.md`](prototype/THEORY_TRACEABILITY.md) — mapping from report concepts to implementation evidence
- [`PRODUCT.md`](PRODUCT.md) and [`DESIGN.md`](DESIGN.md) — product and interface direction
- [`prototype/ResultsBenchmarks/`](prototype/ResultsBenchmarks/) — benchmark JSON, CSV, charts, and validation evidence

## Data and validation boundary

The principal replay uses the open MIMIC-IV Clinical Database Demo v2.2 and openFDA metformin label evidence. Real de-identified demo records are used for metformin/eGFR replay; expiry assumptions, envelope widths, some rate limits, drug-X/creatinine examples, and injected faults remain explicit prototype fixtures. They are labelled as such in the application and must not be interpreted as clinical truth.

Hosted NVIDIA models may draft synthetic pseudonymised advice when `NVIDIA_API_KEY` is configured, but they never participate in the order-gate decision. Do not commit API keys or other secrets.

## Verification

```bash
cd prototype
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Current local verification: 19 tests passed.
