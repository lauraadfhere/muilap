renderLayout("/benchmarks");

const endpoints = {
  mimic: ["/api/benchmarks/mimic", "real replay"],
  snapshot: ["/api/benchmarks/run-snapshot", "full snapshot"],
  scenarios: ["/api/benchmarks/scenarios", "scenario matrix"],
  oracle: ["/api/benchmarks/oracle", "random oracle"],
  counterfactual: ["/api/benchmarks/counterfactual", "counterfactual dependency test"],
  concurrency: ["/api/benchmarks/concurrency", "concurrency single-use test"],
  audit: ["/api/benchmarks/audit", "audit integrity test"],
  models: ["/api/benchmarks/models", "hosted model comparison"],
};

function table(headers, rows) {
  return `<table><thead><tr>${headers.map(h => `<th>${escapeHtml(h)}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table>`;
}

function summarizeReal(real) {
  const injectedRows = Object.entries(real.injected_faults).map(([name, row]) => `
    <tr><td>${escapeHtml(name.replaceAll("_", " "))}</td><td>${escapeHtml(row.expected)}</td><td class="numeric">${row.correct}/${row.of}</td><td class="numeric">${percent(row.correct, row.of)}</td></tr>`);
  const methodRows = Object.entries(real.method_scores).map(([name, row]) => `
    <tr><td>${escapeHtml(name)}</td><td class="numeric">${row.allow}</td><td class="numeric">${row.stop}</td><td class="numeric">${row.unsafe_allow}</td><td class="numeric">${row.needless_stop}</td></tr>`);
  return `
    <div class="popover-grid">
      ${metricCard("real cases", real.cases_used, `${real.metformin_subjects} MIMIC demo subjects`)}
      ${metricCard("median latency", fmtMs(real.latency.median_ms), `p95 ${fmtMs(real.latency.p95_ms)}`)}
      ${metricCard("natural decisions", `A ${real.natural_decision_counts.ALLOW} / H ${real.natural_decision_counts.HOLD} / F ${real.natural_decision_counts.FREEZE}`, "real order-time checkpoints")}
      ${metricCard("injected faults", `${Object.values(real.injected_faults).reduce((s, r) => s + r.correct, 0)}/${Object.values(real.injected_faults).reduce((s, r) => s + r.of, 0)}`, "detected as expected")}
    </div>
    <h3>Method comparison</h3>${table(["Method", "Allow", "Stop", "Unsafe allows", "Needless stops"], methodRows)}
    <h3>Injected fault detection</h3>${table(["Fault", "Expected", "Correct", "Rate"], injectedRows)}
    <p class="help">${escapeHtml(real.measurement_note)}</p>`;
}

function summarizeScenarios(data) {
  const methodRows = Object.entries(data.method_scores).map(([name, row]) => `
    <tr><td>${escapeHtml(name)}</td><td class="numeric">${row.unsafe_allow}</td><td class="numeric">${row.needless_stop}</td><td class="numeric">${row.correct}</td></tr>`);
  const scenarioRows = Object.entries(data.scenarios).map(([name, row]) => `
    <tr><td>${escapeHtml(name.replaceAll("_", " "))}</td><td>${escapeHtml(row.expected)}</td><td class="numeric">${row.correct}/${row.of}</td><td class="numeric">${percent(row.correct, row.of)}</td></tr>`);
  return `
    <div class="popover-grid">
      ${metricCard("cases", data.cases_per_scenario * Object.keys(data.scenarios).length, `${data.cases_per_scenario} per scenario`)}
      ${metricCard("envelope correct", data.method_scores.envelopeGate.correct, "seeded expected decisions")}
      ${metricCard("median gate time", fmtMs(data.median_ms), `p95 ${fmtMs(data.p95_ms)}`)}
      ${metricCard("unsafe envelope allows", data.method_scores.envelopeGate.unsafe_allow, "target zero")}
    </div>
    <h3>Method totals</h3>${table(["Method", "Unsafe allows", "Needless stops", "Correct"], methodRows)}
    <h3>Scenario families</h3>${table(["Scenario", "Expected", "Correct", "Accuracy"], scenarioRows)}`;
}

function summarizeModels(data) {
  const rows = data.rows.map(row => `
    <tr><td>${escapeHtml(row.label)}</td><td class="mono">${escapeHtml(row.model)}</td><td>${row.ok ? '<span class="validation-ok">responded</span>' : '<span class="validation-bad">failed</span>'}</td><td>${row.structured_output ? "yes" : "no"}</td><td class="numeric">${fmtNumber(row.latency_seconds, 3)} s</td><td>${escapeHtml(row.error || row.dose_mg || "")}</td></tr>`);
  return `
    <div class="popover-grid">
      ${metricCard("models measured", data.rows.length, "same synthetic pseudonymised case")}
      ${metricCard("fastest structured", data.fastest_structured_model ? data.fastest_structured_model.label : "none", data.fastest_structured_model ? `${fmtNumber(data.fastest_structured_model.latency_seconds, 3)} s` : "no passing hosted response")}
    </div>
    ${table(["Model", "Endpoint ID", "Response", "Structured", "Latency", "Dose/error"], rows)}
    <p class="help">${escapeHtml(data.note)}</p>`;
}

function summarizeGeneric(kind, data) {
  if (kind === "snapshot") return summarizeReal(data.snapshot.real_data_metformin_replay);
  if (kind === "mimic") return summarizeReal(data);
  if (kind === "scenarios") return summarizeScenarios(data);
  if (kind === "models") return summarizeModels(data);
  if (kind === "oracle") {
    return `<div class="popover-grid">
      ${metricCard("cases", data.cases, "random later eGFR values")}
      ${metricCard("unsafe allows", data.unsafe_allows, "theorem target: zero")}
      ${metricCard("allowed", data.allowed, "unchanged orders")}
      ${metricCard("rule-passing stops", data.stops_where_rule_passes, "envelope/rate conservatism")}
    </div>`;
  }
  if (kind === "counterfactual") {
    return `<div class="popover-grid">
      ${metricCard("missed dependencies", data.missed_dependencies.join(", ") || "none", "expected fixture omission: weight_kg")}
      ${metricCard("selective recheck", data.selective_recheck_allowed ? "allowed" : "blocked", "correct outcome for this fixture")}
    </div>`;
  }
  if (kind === "concurrency") {
    return `<div class="popover-grid">
      ${metricCard("decisions", data.decisions.join(" + "), "two concurrent commits")}
      ${metricCard("single use", data.passed ? "passed" : "failed", "exactly one ALLOW expected")}
    </div>`;
  }
  if (kind === "audit") {
    return `<div class="popover-grid">
      ${metricCard("live chain", data.live_chain.ok ? "valid" : "failed", `${data.live_chain.events} events`)}
      ${metricCard("tamper simulation", data.tamper_simulation.passed ? "passed" : "failed", `detected at sequence ${data.tamper_simulation.detected_at_seq}`)}
    </div>`;
  }
  return "<p>Result loaded.</p>";
}

async function runBenchmark(kind, button) {
  const [path, label] = endpoints[kind];
  setBusy(button, true, "Running");
  const rawHost = document.getElementById("benchmarkRaw");
  const summaryHost = document.getElementById("benchmarkSummary");
  rawHost.textContent = "{}";
  summaryHost.innerHTML = `<p>Running ${escapeHtml(label)}…</p>`;
  try {
    const body = kind === "scenarios" || kind === "oracle" ? { n: kind === "oracle" ? 1000 : 100, seed: 42 } : {};
    const data = await post(path, body);
    summaryHost.innerHTML = summarizeGeneric(kind, data);
    rawHost.textContent = JSON.stringify(data, null, 2);
  } catch (error) {
    renderError(summaryHost, error);
    rawHost.textContent = error.message;
  } finally {
    setBusy(button, false);
  }
}

async function renderSnapshotSummary() {
  const host = document.getElementById("snapshotSummary");
  const snapshot = await loadLatestSnapshot();
  if (!snapshot) {
    host.innerHTML = "<p>No immutable snapshot exists yet. Run the full snapshot benchmark or the command-line runner.</p>";
    return;
  }
  const real = snapshot.real_data_metformin_replay;
  host.innerHTML = `
    <dl class="key-value">
      <dt>Generated</dt><dd>${escapeHtml(snapshot.generated_at_utc)}</dd>
      <dt>Real cases</dt><dd>${real.cases_used}</dd>
      <dt>Median latency</dt><dd>${fmtMs(real.latency.median_ms)}</dd>
      <dt>Concurrency</dt><dd>${snapshot.concurrency_single_use?.passed ? "passed" : "not run"}</dd>
      <dt>Dataset files valid</dt><dd>${snapshot.dataset_validation.valid ? '<span class="validation-ok">yes</span>' : '<span class="validation-bad">no</span>'}</dd>
    </dl>
    <p><a href="/charts">Open the charts derived from this snapshot</a></p>`;
}

function initBenchmarks() {
  document.querySelectorAll("[data-run]").forEach(button => button.addEventListener("click", () => runBenchmark(button.dataset.run, button)));
  renderSnapshotSummary();
}

initBenchmarks();
