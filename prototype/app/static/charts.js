renderLayout("/charts");

let snapshot = null;

const palette = {
  ink: "#111111",
  rule: "#c9c9c9",
  allow: "#137333",
  hold: "#8a5700",
  freeze: "#b3261e",
  blue: "#0645ad",
  red: "#b31b1b",
  softBlue: "#d9e8f7",
  softGreen: "#dff0e2",
  softAmber: "#fff1cf",
};

function canvasContext(id) {
  const canvas = document.getElementById(id);
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const width = Math.max(280, Math.floor(rect.width));
  const height = Math.max(220, Math.floor(rect.height));
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, width, height);
  return { ctx, width, height };
}

function text(ctx, value, x, y, options = {}) {
  ctx.fillStyle = options.color || palette.ink;
  ctx.font = `${options.weight || 400} ${options.size || 11}px Arial, sans-serif`;
  ctx.textAlign = options.align || "left";
  ctx.textBaseline = options.baseline || "middle";
  ctx.fillText(String(value), x, y);
}

function horizontalBars(id, rows, options = {}) {
  const surface = canvasContext(id);
  if (!surface) return;
  const { ctx, width, height } = surface;
  const left = options.left || 150;
  const right = 32;
  const top = 24;
  const rowH = Math.min(46, (height - top - 24) / Math.max(1, rows.length));
  const max = Math.max(1, ...rows.map(r => r.value));
  ctx.strokeStyle = palette.ink;
  ctx.beginPath();
  ctx.moveTo(left, 12);
  ctx.lineTo(left, height - 18);
  ctx.lineTo(width - 10, height - 18);
  ctx.stroke();
  rows.forEach((row, index) => {
    const y = top + index * rowH;
    const barW = (width - left - right) * (row.value / max);
    ctx.fillStyle = row.color || palette.blue;
    ctx.fillRect(left, y + 5, barW, rowH - 12);
    text(ctx, row.label, left - 8, y + rowH / 2, { align: "right", weight: 700 });
    text(ctx, row.text ?? row.value, left + barW + 6, y + rowH / 2, { size: 11 });
  });
}

function groupedMethodChart(id, scores) {
  const surface = canvasContext(id);
  if (!surface) return;
  const { ctx, width, height } = surface;
  const rows = Object.entries(scores || {});
  const left = 150;
  const base = height - 30;
  const chartH = height - 58;
  const max = Math.max(1, ...rows.flatMap(([, r]) => [r.unsafe_allow, r.needless_stop]));
  const groupW = (width - left - 30) / Math.max(1, rows.length);
  ctx.strokeStyle = palette.ink;
  ctx.beginPath();
  ctx.moveTo(left, 16);
  ctx.lineTo(left, base);
  ctx.lineTo(width - 14, base);
  ctx.stroke();
  rows.forEach(([name, row], index) => {
    const x = left + index * groupW + 18;
    const unsafeH = chartH * (row.unsafe_allow / max);
    const needlessH = chartH * (row.needless_stop / max);
    ctx.fillStyle = palette.freeze;
    ctx.fillRect(x, base - unsafeH, 23, unsafeH);
    ctx.fillStyle = palette.hold;
    ctx.fillRect(x + 28, base - needlessH, 23, needlessH);
    text(ctx, row.unsafe_allow, x + 11, base - unsafeH - 10, { align: "center", size: 10 });
    text(ctx, row.needless_stop, x + 39, base - needlessH - 10, { align: "center", size: 10 });
    text(ctx, name.replace("envelopeGate", "envelope gate"), x + 27, base + 15, { align: "center", size: 10 });
  });
  ctx.fillStyle = palette.freeze;
  ctx.fillRect(left, 3, 10, 10);
  text(ctx, "unsafe allows", left + 15, 8);
  ctx.fillStyle = palette.hold;
  ctx.fillRect(left + 105, 3, 10, 10);
  text(ctx, "needless stops", left + 120, 8);
}

function scenarioAccuracyChart(id, scenarios) {
  const rows = Object.entries(scenarios || {}).map(([name, row]) => ({
    label: name.replaceAll("_", " "),
    value: row.accuracy * 100,
    text: `${fmtNumber(row.accuracy * 100, 1)}%`,
    color: row.accuracy === 1 ? palette.allow : palette.hold,
  }));
  horizontalBars(id, rows, { left: 165 });
}

function decisionChart(real) {
  const counts = real?.natural_decision_counts || {};
  horizontalBars("decisionChart", [
    { label: "ALLOW", value: counts.ALLOW || 0, color: palette.allow },
    { label: "HOLD", value: counts.HOLD || 0, color: palette.hold },
    { label: "FREEZE", value: counts.FREEZE || 0, color: palette.freeze },
  ], { left: 95 });
  const note = document.getElementById("decisionNote");
  if (note && real) note.textContent = `${real.cases_used} real cases; reasons: ${Object.entries(real.natural_reasons).map(([k, v]) => `${k} (${v})`).join(", ")}`;
}

function latencyChart(real) {
  const latency = real?.latency || {};
  horizontalBars("latencyChart", [
    { label: "minimum", value: latency.min_ms || 0, text: fmtMs(latency.min_ms), color: palette.softGreen },
    { label: "median", value: latency.median_ms || 0, text: fmtMs(latency.median_ms), color: palette.allow },
    { label: "95th percentile", value: latency.p95_ms || 0, text: fmtMs(latency.p95_ms), color: palette.hold },
    { label: "maximum", value: latency.max_ms || 0, text: fmtMs(latency.max_ms), color: palette.freeze },
  ], { left: 120 });
}

function egfrChart(real) {
  const surface = canvasContext("egfrChart");
  if (!surface) return;
  const { ctx, width, height } = surface;
  const cases = real?.cases || [];
  const pad = { left: 52, right: 22, top: 18, bottom: 42 };
  const values = cases.flatMap(c => [c.baseline_egfr, c.latest_egfr_at_order]).filter(v => v !== null && v !== undefined);
  const max = Math.max(100, ...values) * 1.08;
  const x = v => pad.left + (width - pad.left - pad.right) * (v / max);
  const y = v => height - pad.bottom - (height - pad.top - pad.bottom) * (v / max);
  ctx.strokeStyle = palette.ink;
  ctx.beginPath();
  ctx.moveTo(pad.left, pad.top);
  ctx.lineTo(pad.left, height - pad.bottom);
  ctx.lineTo(width - pad.right, height - pad.bottom);
  ctx.stroke();
  ctx.strokeStyle = "#999";
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  ctx.moveTo(x(0), y(0));
  ctx.lineTo(x(max), y(max));
  ctx.stroke();
  ctx.setLineDash([]);
  for (const tick of [0, 30, 60, 90, 120]) {
    if (tick > max) continue;
    text(ctx, tick, x(tick), height - pad.bottom + 16, { align: "center", size: 10 });
    text(ctx, tick, pad.left - 9, y(tick), { align: "right", size: 10 });
    ctx.strokeStyle = "#e5e5e5";
    ctx.beginPath();
    ctx.moveTo(x(tick), pad.top);
    ctx.lineTo(x(tick), height - pad.bottom);
    ctx.moveTo(pad.left, y(tick));
    ctx.lineTo(width - pad.right, y(tick));
    ctx.stroke();
  }
  cases.forEach(c => {
    ctx.fillStyle = c.decision === "ALLOW" ? palette.allow : c.decision === "HOLD" ? palette.hold : palette.freeze;
    ctx.beginPath();
    ctx.arc(x(c.baseline_egfr), y(c.latest_egfr_at_order), 5, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#fff";
    ctx.stroke();
  });
  text(ctx, "baseline eGFR", (width + pad.left) / 2, height - 12, { align: "center", weight: 700 });
  ctx.save();
  ctx.translate(13, (height - pad.bottom) / 2);
  ctx.rotate(-Math.PI / 2);
  text(ctx, "latest eGFR", 0, 0, { align: "center", weight: 700 });
  ctx.restore();
}

function faultChart(real) {
  const rows = Object.entries(real?.injected_faults || {}).map(([name, row]) => ({
    label: name.replaceAll("_", " "),
    value: row.correct,
    text: `${row.correct}/${row.of}`,
    color: row.correct === row.of ? palette.allow : palette.hold,
  }));
  horizontalBars("faultChart", rows, { left: 145 });
}

function renderAll() {
  const real = snapshot?.real_data_metformin_replay;
  const synthetic = snapshot?.synthetic_fault_matrix;
  if (!snapshot) {
    ["decisionNote", "snapshotMeta"].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.textContent = "No snapshot loaded.";
    });
    return;
  }
  document.getElementById("snapshotMeta").textContent = `Snapshot ${snapshot.generated_at_utc}; seed ${snapshot.seed}`;
  decisionChart(real);
  latencyChart(real);
  egfrChart(real);
  faultChart(real);
  groupedMethodChart("methodChart", synthetic?.method_scores);
  scenarioAccuracyChart("scenarioChart", synthetic?.scenarios);
}

async function refreshSnapshot() {
  const button = document.getElementById("refreshSnapshotBtn");
  setBusy(button, true, "Benchmarking");
  try {
    await post("/api/benchmarks/run-snapshot");
    snapshot = await loadLatestSnapshot();
    renderAll();
  } catch (error) {
    document.getElementById("snapshotMeta").textContent = error.message;
  } finally {
    setBusy(button, false);
  }
}

async function initCharts() {
  snapshot = await loadLatestSnapshot();
  renderAll();
  document.getElementById("refreshSnapshotBtn").addEventListener("click", refreshSnapshot);
  window.addEventListener("resize", renderAll);
}

initCharts();
