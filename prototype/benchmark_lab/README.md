# Benchmark lab

This folder is the reproducible evidence workspace for the MUILAP Guard prototype.

Run from the `prototype` directory:

```bash
python benchmark_lab/run_benchmarks.py --n 200 --seed 42
```

Outputs:

- `results/latest.json` — complete machine-readable benchmark bundle
- `results/muilap_benchmarks_<timestamp>.json` — immutable run copy
- `results/metformin_cases_latest.csv` — real MIMIC demo metformin case decisions
- `results/metformin_cases_<timestamp>.csv` — immutable CSV copy

The runner downloads missing MIMIC-IV demo CSV gzip files from PhysioNet and validates them against the official `SHA256SUMS.txt`. It does not use MySQL. The full dataset ZIP can be downloaded from the Data page or with the dataset API.

Important interpretation boundary: the real dataset, eGFR equation and metformin eGFR-30 threshold are real, but permit expiry, envelope width and rate limits remain prototype assumptions. Results show implementation fidelity and latency; they do not prove clinical benefit.
