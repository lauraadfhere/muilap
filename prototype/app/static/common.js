const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function fmtNumber(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function fmtMs(value) {
  return `${fmtNumber(value, 3)} ms`;
}

function percent(part, whole) {
  if (!whole) return "—";
  return `${fmtNumber((100 * part) / whole, 1)}%`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
  if (!response.ok) {
    const detail = data?.detail ?? data ?? response.statusText;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail, null, 2));
  }
  return data;
}

function post(path, body = {}) {
  return api(path, { method: "POST", body: JSON.stringify(body) });
}

function iconSvg(name) {
  const icons = {
    chart: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19h16"/><path d="M6 16v-6"/><path d="M11 16V5"/><path d="M16 16v-9"/><path d="M21 16V8"/></svg>',
    shield: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/><path d="M9 12l2 2 4-5"/></svg>',
    database: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><ellipse cx="12" cy="5" rx="7" ry="3"/><path d="M5 5v7c0 1.7 3.1 3 7 3s7-1.3 7-3V5"/><path d="M5 12v7c0 1.7 3.1 3 7 3s7-1.3 7-3v-7"/></svg>',
    cube: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5"/><path d="M12 12v9"/><path d="M12 12L4 7.5"/></svg>',
    download: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12"/><path d="M7 10l5 5 5-5"/><path d="M4 20h16"/></svg>',
    run: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4l12 8-12 8z"/></svg>',
    menu: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16"/><path d="M4 12h16"/><path d="M4 17h16"/></svg>'
  };
  return icons[name] || icons.shield;
}

function renderLayout(active) {
  const headerHost = $("#site-header");
  if (headerHost) {
    const nav = [
      ["/", "Console"],
      ["/concept", "3D concept"],
      ["/charts", "Charts"],
      ["/data", "Data"],
      ["/benchmarks", "Benchmarks"],
    ];
    headerHost.innerHTML = `
      <header class="publisher-header">
        <div class="utility-bar">
          <div class="utility-inner">
            <span>MUILAP Guard research prototype</span>
            <nav aria-label="Prototype status links">
              <a href="/data">Dataset provenance</a>
              <a href="/benchmarks">Validation evidence</a>
              <span>No login · local deployment</span>
            </nav>
          </div>
        </div>
        <div class="main-brandbar">
          <div class="main-brandbar-inner">
            <a class="brand-logo" href="/" aria-label="MUILAP Guard console"><img src="/static/muilap-logo.png" alt="MUILAP"></a>
            <button type="button" class="nav-toggle" id="navToggle" aria-expanded="false" aria-controls="primaryNav">${iconSvg("menu")}Menu</button>
            <nav class="header-nav" id="primaryNav" aria-label="Primary navigation">
              ${nav.map(([href, label]) => `<a href="${href}" class="${active === href ? "active" : ""}">${label}</a>`).join("")}
            </nav>
            <button type="button" class="benchmark-button" id="benchmarkToggle" aria-label="Benchmarks">${iconSvg("chart")}<span class="benchmark-text">Benchmarks</span></button>
          </div>
        </div>
      </header>
      <aside class="benchmark-popover" id="benchmarkPopover" aria-label="Benchmark summary" hidden></aside>`;
  }
  const footerHost = $("#site-footer");
  if (footerHost) {
    footerHost.innerHTML = `
      <footer class="footer">
        <span>MUILAP Guard prototype — order-bound envelope receipts.</span>
        <span>Natural real-data events and injected faults are reported separately.</span>
      </footer>`;
  }
  setupMobileNavigation();
  setupBenchmarkPopover();
}

function setupMobileNavigation() {
  const toggle = $("#navToggle");
  const nav = $("#primaryNav");
  if (!toggle || !nav) return;
  const close = () => {
    nav.classList.remove("open");
    toggle.setAttribute("aria-expanded", "false");
  };
  toggle.addEventListener("click", () => {
    const open = !nav.classList.contains("open");
    nav.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", String(open));
  });
  nav.addEventListener("click", event => {
    if (event.target.closest("a")) close();
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") close();
  });
  window.addEventListener("resize", () => {
    if (window.innerWidth > 760) close();
  });
}

async function loadLatestSnapshot() {
  try {
    return await api("/api/benchmarks/latest");
  } catch {
    return null;
  }
}

function metricCard(label, value, detail) {
  return `<div class="metric-card"><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}<br>${escapeHtml(detail || "")}</span></div>`;
}

async function setupBenchmarkPopover() {
  const toggle = $("#benchmarkToggle");
  const popover = $("#benchmarkPopover");
  if (!toggle || !popover) return;
  const snapshot = await loadLatestSnapshot();
  const real = snapshot?.real_data_metformin_replay;
  const synthetic = snapshot?.synthetic_fault_matrix;
  const concurrency = snapshot?.concurrency_single_use;
  const injected = real?.injected_faults || {};
  const injectedCorrect = Object.values(injected).reduce((sum, row) => sum + (row.correct || 0), 0);
  const injectedTotal = Object.values(injected).reduce((sum, row) => sum + (row.of || 0), 0);
  popover.innerHTML = `
    <div class="button-row" style="justify-content:space-between;margin-bottom:10px">
      <strong>Measured evidence</strong>
      <button type="button" class="quiet" id="closeBenchmarkPopover">Close</button>
    </div>
    <div class="popover-grid">
      ${metricCard("real MIMIC metformin cases", real?.cases_used ?? "—", `${real?.metformin_subjects ?? "—"} subjects in public demo`)}
      ${metricCard("gate latency median", real ? fmtMs(real.latency.median_ms) : "—", `p95 ${real ? fmtMs(real.latency.p95_ms) : "—"}`)}
      ${metricCard("injected faults detected", `${injectedCorrect}/${injectedTotal || "—"}`, "altered, forged, replayed, expired, late and fast-change fixtures")}
      ${metricCard("synthetic matrix correct", synthetic ? `${synthetic.method_scores.envelopeGate.correct}/${synthetic.cases_per_scenario * Object.keys(synthetic.scenarios).length}` : "—", "implementation-fidelity fault matrix")}
    </div>
    <div class="button-row" style="margin-top:12px">
      <a class="button primary" href="/benchmarks">Open benchmark bench</a>
      <a class="button" href="/charts">Open charts</a>
      <span class="help">Concurrency single use: ${concurrency ? (concurrency.passed ? "passed" : "failed") : "not run"}</span>
    </div>`;
  toggle.addEventListener("click", () => {
    const open = !popover.classList.contains("open");
    popover.classList.toggle("open", open);
    popover.hidden = !open;
  });
  popover.addEventListener("click", (event) => {
    if (event.target?.id === "closeBenchmarkPopover") {
      popover.classList.remove("open");
      popover.hidden = true;
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      popover.classList.remove("open");
      popover.hidden = true;
    }
  });
}

function decisionPill(decision) {
  const cls = String(decision || "").toLowerCase();
  return `<span class="pill ${cls}">${escapeHtml(decision || "—")}</span>`;
}

function renderChecks(checks) {
  if (!checks?.length) return "<p>No checks recorded.</p>";
  return `<table><thead><tr><th>Check</th><th>Pass</th><th>Detail</th></tr></thead><tbody>${checks.map(c => `
    <tr><td>${escapeHtml(c.name)}</td><td>${c.pass ? '<span class="validation-ok">yes</span>' : '<span class="validation-bad">no</span>'}</td><td>${escapeHtml(c.detail)}</td></tr>`).join("")}</tbody></table>`;
}

function setBusy(button, busy, busyText = "Running") {
  if (!button) return;
  if (busy) {
    button.dataset.label = button.textContent;
    button.textContent = busyText;
    button.classList.add("loading");
    button.disabled = true;
  } else {
    button.textContent = button.dataset.label || button.textContent;
    button.classList.remove("loading");
    button.disabled = false;
  }
}

function renderError(target, error) {
  target.innerHTML = `<div class="decision-banner freeze"><span>Error</span><small>${escapeHtml(error.message || error)}</small></div>`;
}
