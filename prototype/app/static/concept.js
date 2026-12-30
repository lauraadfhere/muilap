renderLayout("/concept");

let snapshot = null;
let rotationX = -0.35;
let rotationY = 0.65;
let dragging = false;
let autoRotate = true;
let lastPointer = null;

const nodes = [
  { id: "question", label: "Clinician question", zone: "untrusted", x: -4.2, y: -1.1, z: -0.6 },
  { id: "notes", label: "Notes as data", zone: "untrusted", x: -4.0, y: 1.1, z: 0.3 },
  { id: "phi", label: "Pseudonymisation", zone: "release", x: -2.7, y: 0.7, z: -0.2 },
  { id: "llm", label: "LLM draft", zone: "untrusted", x: -2.35, y: -1.45, z: 0.85 },
  { id: "checks", label: "Deterministic checks", zone: "trusted", x: -0.75, y: -0.45, z: -0.35 },
  { id: "signer", label: "Receipt signer", zone: "trusted", x: 0.7, y: -0.9, z: 0.2 },
  { id: "vault", label: "Identity vault", zone: "release", x: -0.4, y: 1.5, z: 0.4 },
  { id: "release", label: "One release", zone: "release", x: 1.1, y: 1.2, z: -0.2 },
  { id: "orderform", label: "Linked order", zone: "order", x: 2.2, y: -1.1, z: -0.3 },
  { id: "gate", label: "ORDER GATE", zone: "order", x: 3.4, y: 0.0, z: 0.4, metric: true },
  { id: "db", label: "Atomic single use", zone: "trusted", x: 4.55, y: 0.9, z: -0.75 },
  { id: "recall", label: "Recall service", zone: "order", x: 3.1, y: 2.0, z: 0.8 },
  { id: "audit", label: "Audit chain", zone: "trusted", x: 4.6, y: 2.0, z: -0.7 },
];

const edges = [
  ["question", "phi"], ["notes", "phi"], ["phi", "llm"], ["llm", "checks"],
  ["checks", "signer"], ["signer", "vault"], ["vault", "release"], ["release", "orderform"],
  ["orderform", "gate"], ["gate", "db"], ["db", "audit"], ["recall", "gate"], ["signer", "gate"],
];

const mobilePositions = {
  question: { x: -1.35, y: -4.8, z: -0.1 },
  notes: { x: 1.35, y: -4.8, z: 0.1 },
  phi: { x: 0.0, y: -3.85, z: 0.0 },
  llm: { x: -1.15, y: -2.9, z: 0.15 },
  checks: { x: 1.15, y: -1.95, z: -0.1 },
  signer: { x: -1.15, y: -1.0, z: 0.1 },
  vault: { x: 1.15, y: -0.1, z: -0.1 },
  release: { x: -1.15, y: 0.8, z: 0.1 },
  orderform: { x: 1.1, y: 1.72, z: -0.1 },
  gate: { x: -0.55, y: 2.72, z: 0.15 },
  db: { x: 1.45, y: 3.58, z: -0.1 },
  recall: { x: -1.7, y: 3.55, z: 0.2 },
  audit: { x: 0.0, y: 4.55, z: 0.0 },
};

function layoutNodes(width) {
  if (width >= 560) return nodes;
  return nodes.map(node => ({ ...node, ...(mobilePositions[node.id] || {}) }));
}

const zoneColors = {
  untrusted: "#d9e8f7",
  trusted: "#dff0e2",
  release: "#fff1cf",
  order: "#f5d6d3",
};

function project(point) {
  const cy = Math.cos(rotationY), sy = Math.sin(rotationY);
  const cx = Math.cos(rotationX), sx = Math.sin(rotationX);
  const x1 = point.x * cy + point.z * sy;
  const z1 = -point.x * sy + point.z * cy;
  const y1 = point.y * cx - z1 * sx;
  const z2 = point.y * sx + z1 * cx;
  const focal = 7.5;
  const perspective = focal / (focal + z2);
  return {
    x: x1 * perspective,
    y: y1 * perspective,
    z: z2,
    p: perspective,
  };
}

function canvasMetrics(node, compact = false) {
  const real = snapshot?.real_data_metformin_replay;
  if (!real) return [];
  const injectedCorrect = Object.values(real.injected_faults || {}).reduce((s, r) => s + r.correct, 0);
  const injectedTotal = Object.values(real.injected_faults || {}).reduce((s, r) => s + r.of, 0);
  if (node.id === "gate") return compact
    ? [`${real.cases_used} cases`, `med ${fmtMs(real.latency.median_ms)}`]
    : [`${real.cases_used} real cases`, `median ${fmtMs(real.latency.median_ms)}`];
  if (node.id === "db") return [`p95 ${fmtMs(real.latency.p95_ms)}`];
  if (node.id === "audit") return compact
    ? [`${snapshot?.audit?.tamper_simulation?.passed ? "tamper pass" : "audit pending"}`]
    : [`${snapshot?.audit?.tamper_simulation?.passed ? "tamper test passed" : "audit test pending"}`];
  if (node.id === "checks") return compact
    ? [`${injectedCorrect}/${injectedTotal} faults`]
    : [`${injectedCorrect}/${injectedTotal} injected checks`];
  return [];
}

function drawConcept() {
  const canvas = $("#conceptCanvas");
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const width = Math.max(320, Math.floor(rect.width));
  const height = Math.max(420, Math.floor(rect.height));
  if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
    canvas.width = width * dpr;
    canvas.height = height * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const backdrop = ctx.createLinearGradient(0, 0, 0, height);
  backdrop.addColorStop(0, "#fbfdfe");
  backdrop.addColorStop(0.58, "#f3f7f9");
  backdrop.addColorStop(1, "#eaf0f3");
  ctx.fillStyle = backdrop;
  ctx.fillRect(0, 0, width, height);
  const glow = ctx.createRadialGradient(width * 0.52, height * 0.44, 10, width * 0.52, height * 0.44, Math.max(width, height) * 0.55);
  glow.addColorStop(0, "rgba(0, 113, 185, 0.085)");
  glow.addColorStop(1, "rgba(0, 113, 185, 0)");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);
  ctx.strokeStyle = "rgba(0, 50, 78, 0.055)";
  ctx.lineWidth = 1;
  for (let gy = 70; gy < height; gy += 58) {
    ctx.beginPath();
    ctx.moveTo(0, gy);
    ctx.lineTo(width, gy);
    ctx.stroke();
  }

  if (autoRotate && !dragging) rotationY += 0.0022;

  const compact = width < 560;
  const layout = layoutNodes(width);
  const raw = new Map(layout.map(node => [node.id, { ...project(node), node }]));
  const xs = layout.map(node => raw.get(node.id).x);
  const ys = layout.map(node => raw.get(node.id).y);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const spanX = Math.max(1, maxX - minX);
  const spanY = Math.max(1, maxY - minY);
  let scale = Math.min((width * 0.88) / spanX, (height * 0.72) / spanY, height / 3.3);
  const centreX = (minX + maxX) / 2;
  const centreY = (minY + maxY) / 2;

  function nodeDimensions(node, point) {
    const metrics = canvasMetrics(node, compact);
    const sizeScale = compact
      ? Math.max(0.72, Math.min(0.98, 0.86 + (point.p - 1) * 0.34))
      : Math.max(0.84, Math.min(1.14, 0.96 + (point.p - 1) * 0.42));
    const longestLine = Math.max(node.label.length, ...metrics.map(line => line.length));
    const w = Math.max(compact ? 82 : 126, longestLine * (compact ? 5.2 : 7.2)) * sizeScale;
    const h = ((compact ? 32 : 44) + metrics.length * (compact ? 10 : 14)) * sizeScale;
    return { w, h, sizeScale, metrics };
  }

  function placeNodes(currentScale) {
    return new Map(layout.map(node => {
      const point = raw.get(node.id);
      return [node.id, {
        ...point,
        x: width / 2 + (point.x - centreX) * currentScale,
        y: height / 2 + (point.y - centreY) * currentScale,
      }];
    }));
  }

  function placementBounds(positions) {
    let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
    for (const node of layout) {
      const point = positions.get(node.id);
      const box = nodeDimensions(node, point);
      left = Math.min(left, point.x - box.w / 2);
      right = Math.max(right, point.x + box.w / 2);
      top = Math.min(top, point.y - box.h / 2);
      bottom = Math.max(bottom, point.y + box.h / 2);
    }
    return { left, right, top, bottom, width: right - left, height: bottom - top };
  }

  const topPad = compact ? 18 : 24;
  const bottomPad = compact ? 76 : 62;
  const availableHeight = Math.max(260, height - topPad - bottomPad);
  let projected = placeNodes(scale);
  for (let pass = 0; pass < 3; pass += 1) {
    const bounds = placementBounds(projected);
    const fit = Math.min((width * 0.92) / Math.max(1, bounds.width), availableHeight / Math.max(1, bounds.height));
    if (fit >= 0.98) break;
    scale *= fit;
    projected = placeNodes(scale);
  }
  const finalBounds = placementBounds(projected);
  const shiftX = width / 2 - (finalBounds.left + finalBounds.right) / 2;
  const shiftY = topPad + availableHeight / 2 - (finalBounds.top + finalBounds.bottom) / 2;
  projected.forEach(point => {
    point.x += shiftX;
    point.y += shiftY;
  });
  const sortedEdges = edges.map(([a, b]) => ({ a: projected.get(a), b: projected.get(b), depth: (projected.get(a).z + projected.get(b).z) / 2 })).sort((x, y) => x.depth - y.depth);
  for (const edge of sortedEdges) {
    const alpha = Math.max(0.3, Math.min(0.92, 0.72 - edge.depth * 0.08));
    ctx.strokeStyle = edge.a.node.zone === "order" || edge.b.node.zone === "order" ? `rgba(179,27,27,${alpha})` : `rgba(17,17,17,${alpha})`;
    ctx.lineWidth = edge.a.node.id === "recall" || edge.b.node.id === "recall" ? 2.5 : 1.5;
    ctx.setLineDash(edge.a.node.id === "recall" || edge.b.node.id === "recall" ? [7, 5] : []);
    ctx.beginPath();
    ctx.moveTo(edge.a.x, edge.a.y);
    ctx.lineTo(edge.b.x, edge.b.y);
    ctx.stroke();
  }
  ctx.setLineDash([]);

  const drawNodes = layout.map(node => ({ node, p: projected.get(node.id) })).sort((a, b) => a.p.z - b.p.z);
  for (const item of drawNodes) {
    const { node, p } = item;
    const box = nodeDimensions(node, p);
    const metrics = box.metrics;
    const sizeScale = box.sizeScale;
    const w = box.w;
    const h = box.h;
    const x = p.x - w / 2;
    const y = p.y - h / 2;
    ctx.save();
    ctx.globalAlpha = Math.max(0.72, Math.min(1, 1.05 - p.z * 0.08));
    ctx.shadowColor = "rgba(0, 31, 50, 0.18)";
    ctx.shadowBlur = 15;
    ctx.shadowOffsetY = 7;
    ctx.fillStyle = zoneColors[node.zone];
    ctx.strokeStyle = node.zone === "order" ? "#8d1717" : "#111";
    ctx.lineWidth = node.id === "gate" ? 2.5 : 1.2;
    ctx.beginPath();
    ctx.rect(x, y, w, h);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#111";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = `${Math.max(compact ? 9.5 : 10, (compact ? 12 : 13) * sizeScale)}px "Source Sans 3", Arial, sans-serif`;
    ctx.fillText(node.label, p.x, y + (compact ? 13 : 17) * sizeScale);
    ctx.font = `${Math.max(compact ? 8.5 : 9, 10.5 * sizeScale)}px Courier New, monospace`;
    metrics.forEach((line, index) => ctx.fillText(line, p.x, y + ((compact ? 26 : 33) + index * (compact ? 10 : 13)) * sizeScale));
    ctx.restore();
  }

  window.setTimeout(() => requestAnimationFrame(drawConcept), 33);
}

function resetRotation() {
  if (window.innerWidth < 560) {
    rotationX = -0.08;
    rotationY = 0.35;
    autoRotate = false;
    return;
  }
  rotationX = -0.35;
  rotationY = 0.65;
  autoRotate = true;
}

function setupPointer() {
  const canvas = $("#conceptCanvas");
  canvas.addEventListener("pointerdown", event => {
    dragging = true;
    autoRotate = false;
    lastPointer = [event.clientX, event.clientY];
    canvas.classList.add("dragging");
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", event => {
    if (!dragging || !lastPointer) return;
    const [lx, ly] = lastPointer;
    rotationY += (event.clientX - lx) * 0.008;
    rotationX += (event.clientY - ly) * 0.008;
    rotationX = Math.max(-1.2, Math.min(1.2, rotationX));
    lastPointer = [event.clientX, event.clientY];
  });
  ["pointerup", "pointercancel", "pointerleave"].forEach(type => canvas.addEventListener(type, () => {
    dragging = false;
    canvas.classList.remove("dragging");
  }));
  canvas.addEventListener("dblclick", resetRotation);
}

function renderEvidence() {
  const real = snapshot?.real_data_metformin_replay;
  if (!real) {
    $("#realEvidence").innerHTML = '<p>No benchmark snapshot was found. Run <code>python benchmark_lab/run_benchmarks.py</code> from the prototype directory.</p>';
    $("#caseTable").innerHTML = "<p>No cases available.</p>";
    return;
  }
  const injectedCorrect = Object.values(real.injected_faults).reduce((s, r) => s + r.correct, 0);
  const injectedTotal = Object.values(real.injected_faults).reduce((s, r) => s + r.of, 0);
  $("#realEvidence").innerHTML = `
    <dl class="key-value">
      <dt>Dataset</dt><dd><a href="${real.dataset_url}">${escapeHtml(real.dataset)}</a></dd>
      <dt>Cases</dt><dd>${real.cases_used} real metformin order cases (${real.metformin_subjects} subjects in demo)</dd>
      <dt>Natural decisions</dt><dd>${decisionPill("ALLOW")} ${real.natural_decision_counts.ALLOW} &nbsp; ${decisionPill("HOLD")} ${real.natural_decision_counts.HOLD} &nbsp; ${decisionPill("FREEZE")} ${real.natural_decision_counts.FREEZE}</dd>
      <dt>Median gate time</dt><dd>${fmtMs(real.latency.median_ms)}</dd>
      <dt>95th percentile</dt><dd>${fmtMs(real.latency.p95_ms)}</dd>
      <dt>Injected faults</dt><dd>${injectedCorrect}/${injectedTotal} detected as expected</dd>
      <dt>Interpretation</dt><dd>${escapeHtml(real.measurement_note)}</dd>
    </dl>
    <table>
      <caption>Method comparison on real replay checkpoints</caption>
      <thead><tr><th>Method</th><th class="numeric">Allow</th><th class="numeric">Stop</th><th class="numeric">Unsafe allows</th><th class="numeric">Needless stops</th></tr></thead>
      <tbody>${Object.entries(real.method_scores).map(([name, row]) => `
        <tr><td>${escapeHtml(name)}</td><td class="numeric">${row.allow}</td><td class="numeric">${row.stop}</td><td class="numeric">${row.unsafe_allow}</td><td class="numeric">${row.needless_stop}</td></tr>`).join("")}</tbody>
    </table>`;
  $("#caseTable").innerHTML = `
    <table>
      <thead><tr><th>Subject</th><th>Order time</th><th class="numeric">Dose</th><th class="numeric">Baseline eGFR</th><th class="numeric">Latest eGFR</th><th class="numeric">New results</th><th>Decision</th><th>Reason</th></tr></thead>
      <tbody>${real.cases.map(c => `
        <tr><td class="mono">${escapeHtml(c.subject_id)}</td><td>${escapeHtml(c.order_time)}</td><td class="numeric">${fmtNumber(c.dose_mg, 0)} mg</td><td class="numeric">${fmtNumber(c.baseline_egfr, 1)}</td><td class="numeric">${fmtNumber(c.latest_egfr_at_order, 1)}</td><td class="numeric">${c.new_results_before_order}</td><td>${decisionPill(c.decision)}</td><td>${escapeHtml(c.reason)}</td></tr>`).join("")}</tbody>
    </table>`;
}

async function initConcept() {
  resetRotation();
  snapshot = await loadLatestSnapshot();
  renderEvidence();
  setupPointer();
  requestAnimationFrame(drawConcept);
}

initConcept();
