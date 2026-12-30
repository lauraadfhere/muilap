# MUILAP Guard benchmark results

Generated: `2026-12-30T12:26:01.226343+00:00`

## Real-data replay

- Dataset: [MIMIC-IV Clinical Database Demo v2.2](https://physionet.org/content/mimic-iv-demo/2.2/) — Open Data Commons Open Database License v1.0
- Real metformin cases used: **8** from 11 demo subjects
- Natural decisions: ALLOW **5**, HOLD **0**, FREEZE **3**
- Gate latency: median **0.997 ms**, p95 **2.154 ms**
- Rule evidence: Severe renal impairment: eGFR below 30 mL/min/1.73 m2 is contraindicated.

## Synthetic implementation-fidelity matrix

- Envelope gate correct: **1400**
- Envelope unsafe allows: **0**
- anyChangeBlocks needless stops: **100**

## Files

- `latest.json` — complete machine-readable evidence bundle
- `metformin_cases_latest.csv` — real replay case table
- `real_decision_counts.svg`, `real_gate_latency_ms.svg`, `real_egfr_movement.svg`, `injected_fault_detection.svg`, `synthetic_method_unsafe_allows.svg`

> Interpretation boundary: natural events and injected faults are separate. These results validate mechanism fidelity and latency on the public demo; they do not prove clinical effectiveness.