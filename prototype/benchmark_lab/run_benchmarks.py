"""Reproducible benchmark runner for the MUILAP Guard prototype.

Writes machine-readable JSON, CSV evidence, a markdown summary and SVG charts into
`prototype/ResultsBenchmarks` and mirrors the canonical JSON into benchmark_lab/results
for compatibility.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

PROTOTYPE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROTOTYPE_ROOT))

from app import benchmarks, datasets, services  # noqa: E402
from app.mimic_real import mimic_metformin_replay  # noqa: E402

LEGACY_RESULTS_DIR = Path(__file__).resolve().parent / "results"
RESULTS_DIR = PROTOTYPE_ROOT / "ResultsBenchmarks"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def svg_barh(path: Path, title: str, rows: list[dict], width: int = 920) -> None:
    row_h = 46
    height = 86 + row_h * len(rows)
    left = 220
    right = 80
    max_value = max([float(row["value"]) for row in rows] + [1.0])
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="24" y="34" font-family="Inter,Arial" font-size="24" font-weight="600" fill="#00324e">{escape(title)}</text>',
        f'<line x1="{left}" y1="52" x2="{left}" y2="{height-24}" stroke="#111"/>',
    ]
    for index, row in enumerate(rows):
        y = 62 + index * row_h
        value = float(row["value"])
        bar_w = (width - left - right) * value / max_value
        parts.extend([
            f'<text x="{left-12}" y="{y+19}" text-anchor="end" font-family="Inter,Arial" font-size="13" fill="#111">{escape(str(row["label"]))}</text>',
            f'<rect x="{left}" y="{y}" width="{bar_w:.2f}" height="25" fill="{row.get("color", "#0645ad")}"/>',
            f'<text x="{left+bar_w+8:.2f}" y="{y+18}" font-family="Inter,Arial" font-size="13" fill="#111">{escape(str(row.get("text", row["value"])))}</text>',
        ])
    parts.append('</svg>')
    path.write_text("\n".join(parts), encoding="utf-8")


def svg_egfr_scatter(path: Path, cases: list[dict], width: int = 920, height: int = 520) -> None:
    values = [v for case in cases for v in (case.get("baseline_egfr"), case.get("latest_egfr_at_order")) if v is not None]
    max_value = max([130.0] + [float(v) for v in values]) * 1.05
    left, right, top, bottom = 70, 36, 58, 58

    def x(v: float) -> float:
        return left + (width - left - right) * v / max_value

    def y(v: float) -> float:
        return height - bottom - (height - top - bottom) * v / max_value

    colors = {"ALLOW": "#137333", "HOLD": "#8a5700", "FREEZE": "#b3261e"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        '<text x="24" y="34" font-family="Inter,Arial" font-size="24" font-weight="600" fill="#00324e">Real replay: baseline versus latest eGFR</text>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height-bottom}" stroke="#111"/>',
        f'<line x1="{left}" y1="{height-bottom}" x2="{width-right}" y2="{height-bottom}" stroke="#111"/>',
        f'<line x1="{x(0)}" y1="{y(0)}" x2="{x(max_value)}" y2="{y(max_value)}" stroke="#999" stroke-dasharray="5 4"/>',
    ]
    for tick in (0, 30, 60, 90, 120):
        parts.extend([
            f'<text x="{x(tick)}" y="{height-bottom+22}" text-anchor="middle" font-family="Inter,Arial" font-size="11">{tick}</text>',
            f'<text x="{left-10}" y="{y(tick)+4}" text-anchor="end" font-family="Inter,Arial" font-size="11">{tick}</text>',
            f'<line x1="{x(tick)}" y1="{top}" x2="{x(tick)}" y2="{height-bottom}" stroke="#e7e7e7"/>',
            f'<line x1="{left}" y1="{y(tick)}" x2="{width-right}" y2="{y(tick)}" stroke="#e7e7e7"/>',
        ])
    for case in cases:
        baseline = float(case["baseline_egfr"])
        latest = float(case["latest_egfr_at_order"])
        color = colors.get(case["decision"], "#111")
        parts.append(f'<circle cx="{x(baseline):.2f}" cy="{y(latest):.2f}" r="7" fill="{color}" stroke="#fff" stroke-width="2"><title>{escape(case["subject_id"])}: {escape(case["decision"])}</title></circle>')
    parts.extend([
        f'<text x="{(width+left)/2}" y="{height-14}" text-anchor="middle" font-family="Inter,Arial" font-size="13" font-weight="600">baseline eGFR</text>',
        f'<text x="18" y="{(height-bottom)/2}" transform="rotate(-90 18 {(height-bottom)/2})" text-anchor="middle" font-family="Inter,Arial" font-size="13" font-weight="600">latest eGFR</text>',
        '</svg>',
    ])
    path.write_text("\n".join(parts), encoding="utf-8")


def export_charts(payload: dict, outdir: Path) -> None:
    real = payload["real_data_metformin_replay"]
    counts = real["natural_decision_counts"]
    svg_barh(outdir / "real_decision_counts.svg", "MIMIC demo real-data replay decisions", [
        {"label": "ALLOW", "value": counts["ALLOW"], "color": "#137333"},
        {"label": "HOLD", "value": counts["HOLD"], "color": "#8a5700"},
        {"label": "FREEZE", "value": counts["FREEZE"], "color": "#b3261e"},
    ])
    latency = real["latency"]
    svg_barh(outdir / "real_gate_latency_ms.svg", "Measured gate response time during real replay", [
        {"label": "minimum", "value": latency["min_ms"], "text": f'{latency["min_ms"]:.3f} ms', "color": "#9ac9a8"},
        {"label": "median", "value": latency["median_ms"], "text": f'{latency["median_ms"]:.3f} ms', "color": "#137333"},
        {"label": "95th percentile", "value": latency["p95_ms"], "text": f'{latency["p95_ms"]:.3f} ms', "color": "#8a5700"},
        {"label": "maximum", "value": latency["max_ms"], "text": f'{latency["max_ms"]:.3f} ms', "color": "#b3261e"},
    ])
    svg_barh(outdir / "injected_fault_detection.svg", "Injected validation faults in real replay cases", [
        {"label": name.replace("_", " "), "value": row["correct"], "text": f'{row["correct"]}/{row["of"]}', "color": "#137333" if row["correct"] == row["of"] else "#8a5700"}
        for name, row in real["injected_faults"].items()
    ])
    svg_egfr_scatter(outdir / "real_egfr_movement.svg", real["cases"])
    synthetic = payload["synthetic_fault_matrix"]
    svg_barh(outdir / "synthetic_method_unsafe_allows.svg", "Synthetic fault matrix: unsafe allows", [
        {"label": name, "value": row["unsafe_allow"], "color": "#b3261e" if row["unsafe_allow"] else "#137333"}
        for name, row in synthetic["method_scores"].items()
    ])


def write_summary(payload: dict, path: Path) -> None:
    real = payload["real_data_metformin_replay"]
    synthetic = payload["synthetic_fault_matrix"]
    lines = [
        "# MUILAP Guard benchmark results",
        "",
        f"Generated: `{payload['generated_at_utc']}`",
        "",
        "## Real-data replay",
        "",
        f"- Dataset: [{real['dataset']}]({real['dataset_url']}) — {real['licence']}",
        f"- Real metformin cases used: **{real['cases_used']}** from {real['metformin_subjects']} demo subjects",
        f"- Natural decisions: ALLOW **{real['natural_decision_counts']['ALLOW']}**, HOLD **{real['natural_decision_counts']['HOLD']}**, FREEZE **{real['natural_decision_counts']['FREEZE']}**",
        f"- Gate latency: median **{real['latency']['median_ms']:.3f} ms**, p95 **{real['latency']['p95_ms']:.3f} ms**",
        f"- Rule evidence: {real.get('rule_evidence', {}).get('rule_extract', 'metformin eGFR threshold')}",
        "",
        "## Synthetic implementation-fidelity matrix",
        "",
        f"- Envelope gate correct: **{synthetic['method_scores']['envelopeGate']['correct']}**",
        f"- Envelope unsafe allows: **{synthetic['method_scores']['envelopeGate']['unsafe_allow']}**",
        f"- anyChangeBlocks needless stops: **{synthetic['method_scores']['anyChangeBlocks']['needless_stop']}**",
        "",
        "## Files",
        "",
        "- `latest.json` — complete machine-readable evidence bundle",
        "- `metformin_cases_latest.csv` — real replay case table",
        "- `real_decision_counts.svg`, `real_gate_latency_ms.svg`, `real_egfr_movement.svg`, `injected_fault_detection.svg`, `synthetic_method_unsafe_allows.svg`",
        "",
        "> Interpretation boundary: natural events and injected faults are separate. These results validate mechanism fidelity and latency on the public demo; they do not prove clinical effectiveness.",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=200, help="synthetic cases per fault scenario")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--skip-concurrency", action="store_true")
    parser.add_argument("--skip-models", action="store_true")
    args = parser.parse_args()

    started = datetime.now(timezone.utc)
    dataset_validation = datasets.download_mimic(include_zip=False)
    real = mimic_metformin_replay()
    synthetic = benchmarks.scenario_matrix(n=args.n, seed=args.seed)
    oracle = benchmarks.random_oracle(n=max(1000, args.n * 5), seed=args.seed)
    counterfactual = benchmarks.counterfactual_dependency()
    audit = {"tamper_simulation": benchmarks.audit_tamper_simulation()}
    concurrency = None if args.skip_concurrency else services.concurrent_single_use_test()
    model_results = None
    if os.environ.get("NVIDIA_API_KEY") and not args.skip_models:
        model_results = benchmarks.model_comparison_parallel()

    payload = {
        "generated_at_utc": started.isoformat(),
        "generator": "prototype/benchmark_lab/run_benchmarks.py",
        "python": sys.version,
        "platform": platform.platform(),
        "seed": args.seed,
        "dataset_validation": dataset_validation,
        "real_data_metformin_replay": real,
        "synthetic_fault_matrix": synthetic,
        "random_oracle": oracle,
        "counterfactual_dependency": counterfactual,
        "audit": audit,
        "concurrency_single_use": concurrency,
        "model_comparison": model_results,
        "interpretation_warning": (
            "Real-data timing uses the public MIMIC-IV demo and a real metformin/eGFR rule threshold, "
            "but the envelope rate/expiry assumptions are prototype fixtures. Results validate mechanism "
            "fidelity and latency, not clinical effectiveness."
        ),
    }

    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    LEGACY_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    output = RESULTS_DIR / f"muilap_benchmarks_{stamp}.json"
    write_json(output, payload)
    write_json(RESULTS_DIR / "latest.json", payload)
    write_json(LEGACY_RESULTS_DIR / "latest.json", payload)
    if model_results is not None:
        write_json(RESULTS_DIR / "model_comparison_latest.json", model_results)

    if real.get("cases"):
        for folder in (RESULTS_DIR, LEGACY_RESULTS_DIR):
            csv_path = folder / f"metformin_cases_{stamp}.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(real["cases"][0].keys()))
                writer.writeheader()
                writer.writerows(real["cases"])
            (folder / "metformin_cases_latest.csv").write_text(csv_path.read_text(encoding="utf-8"), encoding="utf-8")

    export_charts(payload, RESULTS_DIR)
    write_summary(payload, RESULTS_DIR / "README.md")

    print(json.dumps({
        "output": str(output),
        "latest": str(RESULTS_DIR / "latest.json"),
        "charts": str(RESULTS_DIR),
        "metformin_cases": real.get("cases_used"),
        "real_latency": real.get("latency"),
        "synthetic_scores": synthetic.get("method_scores"),
        "concurrency": concurrency,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
