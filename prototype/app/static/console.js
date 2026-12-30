renderLayout("/");

let appState = null;
let currentAdvice = null;

function latestEgfr(patient) {
  const rows = patient.readings?.egfr || [];
  if (!rows.length) return "—";
  const latest = rows.reduce((a, b) => (Number(b.measured_at) >= Number(a.measured_at) ? b : a));
  return fmtNumber(latest.value, 1);
}

async function refreshState() {
  appState = await api("/api/state");
  renderPatients();
  renderRecallsAndAudit();
}

function renderPatients() {
  const host = $("#patientState");
  if (!host || !appState) return;
  host.innerHTML = `
    <table>
      <thead><tr><th>ID</th><th>Version</th><th>eGFR</th><th>Allergies</th><th>Weight</th></tr></thead>
      <tbody>${appState.patients.map(p => `
        <tr>
          <td class="mono">${escapeHtml(p.pid)}</td>
          <td class="numeric">${p.version}</td>
          <td class="numeric">${latestEgfr(p)}</td>
          <td>${escapeHtml((p.fixed.allergies || []).join(", ") || "none")}</td>
          <td class="numeric">${fmtNumber(p.fixed.weight_kg, 1)} kg</td>
        </tr>`).join("")}
      </tbody>
    </table>
    <details><summary>Selected patient JSON</summary><pre>${escapeHtml(JSON.stringify(appState.patients.find(p => p.pid === $("#patientSelect")?.value) || appState.patients[0], null, 2))}</pre></details>`;
}

function renderRecallsAndAudit() {
  const recalls = appState?.recalls || [];
  $("#recallList").innerHTML = `
    <h3>Recalls</h3>
    ${recalls.length ? `<ul class="artifact-list">${recalls.slice(0, 8).map(r => `
      <li>
        <div class="button-row" style="justify-content:space-between">
          <span><strong>${escapeHtml(r.reason)}</strong><br><span class="mono">${escapeHtml(r.permit_id || "")}</span></span>
          <span class="pill ${r.status === "open" ? "freeze" : "neutral"}">${escapeHtml(r.status)}</span>
        </div>
        ${r.status === "open" ? `<div class="button-row" style="margin-top:7px"><button data-ack="${escapeHtml(r.id)}">Acknowledge</button></div>` : ""}
      </li>`).join("")}</ul>` : "<p>No recalls are open.</p>"}`;
  const audit = appState?.audit_verify || {};
  $("#auditStatus").innerHTML = `
    <h3>Audit chain</h3>
    <dl class="key-value">
      <dt>Integrity</dt><dd>${audit.ok ? '<span class="validation-ok">valid</span>' : '<span class="validation-bad">failed</span>'}</dd>
      <dt>Events</dt><dd>${audit.events ?? "—"}</dd>
      <dt>Head</dt><dd class="mono hash-text">${escapeHtml(audit.head || "—")}</dd>
    </dl>
    <details><summary>Latest audit events</summary><pre>${escapeHtml(JSON.stringify((appState?.audit || []).slice(0, 10), null, 2))}</pre></details>`;
}

async function loadModels() {
  const select = $("#modelSelect");
  const status = $("#modelStatus");
  try {
    const data = await api("/api/models");
    const preferred = data.configured_choices.find(c => c.key === "nvidia-ultra" && c.visible_to_key)
      || data.configured_choices.find(c => c.key === "nvidia-lightning" && c.visible_to_key)
      || data.configured_choices.find(c => c.key === "local");
    const options = data.configured_choices.map(choice => `
      <option value="${escapeHtml(choice.key)}" ${choice.key === preferred.key ? "selected" : ""}>
        ${escapeHtml(choice.label)}${choice.live ? (choice.visible_to_key ? " — visible" : " — key/model unavailable") : " — offline"}
      </option>`).join("");
    select.innerHTML = options;
    const realSelect = $("#realModelSelect");
    if (realSelect) realSelect.innerHTML = options;
    status.innerHTML = `
      <span class="pill neutral">${data.nvidia_visible_count} hosted models visible</span>
      <span>${data.nvidia_error ? escapeHtml(data.nvidia_error) : "NVIDIA endpoint reachable"}</span>`;
  } catch (error) {
    select.innerHTML = '<option value="local">Local deterministic fixture — offline</option>';
    status.textContent = "Model inventory unavailable; offline fixture remains usable.";
  }
}

function renderAdvice(result) {
  const receipt = result.receipt;
  const permit = result.permit;
  $("#adviceOutput").innerHTML = `
    <div class="decision-banner allow"><span>Released</span><small>vault receipt verified once; permit signed</small></div>
    <dl class="key-value">
      <dt>Model</dt><dd>${escapeHtml(result.draft.model_label)} <span class="help">${escapeHtml(result.draft.model)}</span></dd>
      <dt>Latency</dt><dd>${fmtNumber(result.draft.latency_seconds, 3)} s</dd>
      <dt>Receipt</dt><dd class="mono hash-text">${escapeHtml(receipt.body.receipt_id)}</dd>
      <dt>Permit</dt><dd class="mono hash-text">${escapeHtml(permit.body.permit_id)}</dd>
      <dt>Rule/policy</dt><dd class="mono">${escapeHtml(permit.body.rule_version)} / ${escapeHtml(permit.body.policy_version)}</dd>
    </dl>
    <h3>Pseudonymised draft</h3>
    <pre>${escapeHtml(result.pseudonymised_answer)}</pre>
    <h3>Released answer</h3>
    <pre>${escapeHtml(result.released_answer)}</pre>
    <details><summary>Pseudonymised note and detections</summary><pre>${escapeHtml(result.pseudonymised_note)}\n\n${escapeHtml(JSON.stringify(result.detections, null, 2))}</pre></details>
    <h3>Deterministic checks</h3>${renderChecks(result.checks)}
    <h3>Vault release checks</h3>${renderChecks(result.release_checks)}
    <details><summary>Signed receipt artifact</summary><pre>${escapeHtml(JSON.stringify(result.receipt, null, 2))}</pre></details>
    <details><summary>Signed permit artifact</summary><pre>${escapeHtml(JSON.stringify(result.permit, null, 2))}</pre></details>`;
  renderOrderPanel(result);
}

function orderFromInputs() {
  const base = currentAdvice.order;
  return {
    ...base,
    dose_mg: Number($("#doseInput").value),
    route: $("#routeInput").value,
    per_day: Number($("#frequencyInput").value),
    duration_days: Number($("#durationInput").value),
  };
}

function renderOrderPanel(result) {
  const order = result.order;
  $("#orderPanel").innerHTML = `
    <dl class="key-value">
      <dt>Linked permit</dt><dd class="mono hash-text">${escapeHtml(result.permit.body.permit_id)}</dd>
      <dt>Checked order</dt><dd>${order.dose_mg} mg ${escapeHtml(order.route)}, ${order.per_day}×/day for ${order.duration_days} days</dd>
    </dl>
    <div class="grid-3">
      <label>Dose mg<input id="doseInput" type="number" step="1" value="${order.dose_mg}"></label>
      <label>Route<input id="routeInput" value="${escapeHtml(order.route)}"></label>
      <label>Per day<input id="frequencyInput" type="number" step="1" value="${order.per_day}"></label>
    </div>
    <div class="grid-3" style="margin-top:10px">
      <label>Duration days<input id="durationInput" type="number" step="1" value="${order.duration_days}"></label>
      <label>Gate time hours<input id="gateNowInput" type="number" step="0.5" value="6"></label>
      <label>Hold reason<input id="overrideInput" placeholder="required for clinical review in a real system"></label>
    </div>
    <div class="button-row" style="margin-top:12px">
      <button class="primary" id="submitOrderBtn">Commit linked order</button>
      <button id="alterDoseBtn" type="button">Alter dose</button>
      <button class="danger" id="manualRecallBtn" type="button">Recall permit</button>
    </div>
    <p class="help">Submitting the same permit twice tests replay protection. Altering any bound field tests HOLD. FREEZE takes priority over HOLD.</p>`;
  $("#submitOrderBtn").addEventListener("click", submitOrder);
  $("#alterDoseBtn").addEventListener("click", () => {
    $("#doseInput").value = Number($("#doseInput").value) + 500;
  });
  $("#manualRecallBtn").addEventListener("click", manualRecall);
}

async function submitOrder() {
  if (!currentAdvice) return;
  const button = $("#submitOrderBtn");
  setBusy(button, true, "Checking");
  try {
    const result = await post("/api/orders/check", {
      permit_id: currentAdvice.permit.body.permit_id,
      order: orderFromInputs(),
      now: Number($("#gateNowInput").value || 6),
      override_reason: $("#overrideInput").value || null,
    });
    $("#orderResult").innerHTML = `
      <div class="decision-banner ${result.decision.toLowerCase()}"><span>${escapeHtml(result.decision)}</span><small>${escapeHtml(result.reason)}</small></div>
      ${renderChecks(result.checks)}
      <details><summary>Order transaction evidence</summary><pre>${escapeHtml(JSON.stringify(result, null, 2))}</pre></details>`;
  } catch (error) {
    renderError($("#orderResult"), error);
  } finally {
    setBusy(button, false);
    await refreshState();
  }
}

async function manualRecall() {
  if (!currentAdvice) return;
  try {
    await post("/api/recalls/manual", {
      permit_id: currentAdvice.permit.body.permit_id,
      reason: "manual recall from console",
      now: Number($("#gateNowInput")?.value || 6),
    });
    await refreshState();
  } catch (error) {
    renderError($("#orderResult"), error);
  }
}

async function generateAdvice() {
  const button = $("#generateBtn");
  setBusy(button, true, "Generating");
  $("#orderResult").innerHTML = "";
  try {
    const result = await post("/api/advice", {
      patient_id: $("#patientSelect").value,
      question: $("#questionInput").value,
      model_key: $("#modelSelect").value,
      t0: Number($("#t0Input").value || 0),
    });
    currentAdvice = result;
    renderAdvice(result);
  } catch (error) {
    currentAdvice = null;
    renderError($("#adviceOutput"), error);
    $("#orderPanel").innerHTML = "<p>Advice was blocked or generation failed; no permit is available.</p>";
  } finally {
    setBusy(button, false);
    await refreshState();
  }
}

async function applyChange(changeType) {
  try {
    const result = await post("/api/patients/change", {
      patient_id: $("#patientSelect").value,
      change_type: changeType,
      at: Number($("#changeAtInput").value || 6),
    });
    $("#changeOutput").innerHTML = `
      <div class="status-line"><span class="pill neutral">record v${result.patient.version}</span><span>${result.recalls_created.length} recall(s) created</span></div>
      ${result.recalls_created.length ? `<pre>${escapeHtml(JSON.stringify(result.recalls_created, null, 2))}</pre>` : ""}`;
    await refreshState();
  } catch (error) {
    renderError($("#changeOutput"), error);
  }
}

async function loadRealCases() {
  const select = $("#realCaseSelect");
  try {
    const data = await api("/api/real-cases");
    select.innerHTML = data.cases.map(c => `
      <option value="${escapeHtml(c.case_id)}">${escapeHtml(c.case_id)} — ${escapeHtml(c.decision)} — baseline eGFR ${fmtNumber(c.baseline_egfr, 1)}</option>`).join("");
    $("#realModelHelp").textContent = data.model_note;
  } catch (error) {
    select.innerHTML = '<option value="">Real cases unavailable</option>';
    $("#realCaseOutput").innerHTML = `<div class="decision-banner freeze"><span>Dataset unavailable</span><small>${escapeHtml(error.message)}</small></div>`;
  }
}

function updateSmartSelection() {
  const dataset = $("#datasetSelect").value;
  const realCase = $("#realCaseSelect");
  const model = $("#realModelSelect");
  if (dataset === "mimic") {
    realCase.disabled = false;
    model.disabled = true;
    $("#realModelHelp").textContent = "No model is used: the real order already exists and the gate is model-independent.";
  } else {
    realCase.disabled = true;
    model.disabled = false;
    $("#realModelHelp").textContent = "Hosted models are used only with the synthetic pseudonymised fixture below.";
  }
}

function renderRealValidation(result) {
  const natural = result.natural_result;
  const injectedRows = Object.entries(result.injected_results).map(([name, row]) => `
    <tr><td>${escapeHtml(name.replaceAll("_", " "))}</td><td>${escapeHtml(row.expected)}</td><td>${decisionPill(row.result.decision)}</td><td>${row.passed ? '<span class="validation-ok">pass</span>' : '<span class="validation-bad">fail</span>'}</td><td>${escapeHtml(row.result.reason)}</td></tr>`).join("");
  const timelineRows = result.timeline.slice(-16).map(row => `
    <tr><td class="numeric">${fmtNumber(row.measured_at, 2)}</td><td class="numeric">${fmtNumber(row.filed_at, 2)}</td><td class="numeric">${fmtNumber(row.value, 2)}</td><td class="numeric">${fmtNumber(row.source_creatinine_mg_dl, 2)}</td></tr>`).join("");
  $("#realCaseOutput").innerHTML = `
    <div class="decision-banner ${natural.decision.toLowerCase()}"><span>${escapeHtml(natural.decision)}</span><small>${escapeHtml(natural.reason)} — natural real-data checkpoint</small></div>
    <div class="grid-3">
      <div class="metric-card"><strong>${escapeHtml(result.case.subject_id)}</strong><span>de-identified public demo subject<br>admission ${escapeHtml(result.case.hadm_id)}</span></div>
      <div class="metric-card"><strong>${fmtNumber(result.case.baseline_egfr, 1)}</strong><span>baseline eGFR at signed check time</span></div>
      <div class="metric-card"><strong>${fmtNumber(result.case.latest_egfr_at_order, 1)}</strong><span>latest eGFR at real order time</span></div>
    </div>
    <dl class="key-value">
      <dt>Real order</dt><dd>${escapeHtml(result.case.drug)} — ${fmtNumber(result.case.order.dose_mg, 0)} mg, route ${escapeHtml(result.case.order.route)}</dd>
      <dt>Dataset</dt><dd><a href="${result.dataset.url}" target="_blank" rel="noopener">${escapeHtml(result.dataset.name)}</a>, ${escapeHtml(result.dataset.licence)}</dd>
      <dt>Rule evidence</dt><dd>${escapeHtml(result.rule_evidence.rule_extract)} <a href="${result.rule_evidence.query_url}" target="_blank" rel="noopener">openFDA source</a></dd>
      <dt>Model role</dt><dd>${escapeHtml(result.model_note)}</dd>
    </dl>
    <h3>Natural gate checks</h3>${renderChecks(natural.checks)}
    <h3>Injected validation faults</h3>
    <table><thead><tr><th>Fault</th><th>Expected</th><th>Observed</th><th>Test</th><th>Reason</th></tr></thead><tbody>${injectedRows}</tbody></table>
    <h3>Real eGFR timeline fragment</h3>
    <table><thead><tr><th class="numeric">Measured h</th><th class="numeric">Filed h</th><th class="numeric">eGFR</th><th class="numeric">Creatinine</th></tr></thead><tbody>${timelineRows}</tbody></table>
    <details><summary>Signed permit used for this validation</summary><pre>${escapeHtml(JSON.stringify(result.permit, null, 2))}</pre></details>
    <details><summary>Rule label evidence excerpt</summary><pre>${escapeHtml(result.rule_evidence.contraindications_excerpt || result.rule_evidence.error || "No excerpt available")}</pre></details>`;
}

async function runRealValidation() {
  if ($("#datasetSelect").value === "synthetic") {
    $("#requestHeading").scrollIntoView({ behavior: "smooth", block: "start" });
    $("#realCaseOutput").innerHTML = '<div class="notice"><strong>Synthetic fixture selected.</strong> Choose a model in the request panel below, then generate advice. Hosted models are never given real MIMIC records.</div>';
    return;
  }
  const button = $("#runRealCaseBtn");
  setBusy(button, true, "Validating");
  try {
    const result = await post("/api/real-cases/validate", { case_id: $("#realCaseSelect").value });
    renderRealValidation(result);
  } catch (error) {
    renderError($("#realCaseOutput"), error);
  } finally {
    setBusy(button, false);
  }
}

async function resetDemo() {
  const button = $("#resetBtn");
  setBusy(button, true, "Resetting");
  try {
    appState = await post("/api/reset");
    currentAdvice = null;
    $("#adviceOutput").innerHTML = '<div class="empty-state"><strong>Awaiting signed advice</strong><span>Generate a synthetic draft to inspect the receipt, vault release and order-bound permit here.</span></div>';
    $("#orderPanel").innerHTML = '<div class="empty-state compact"><strong>No linked order yet</strong><span>The exact checked order appears here after release, ready for ALLOW/HOLD/FREEZE testing.</span></div>';
    $("#orderResult").innerHTML = "";
    $("#changeOutput").innerHTML = "";
    renderPatients();
    renderRecallsAndAudit();
  } finally {
    setBusy(button, false);
  }
}

async function initConsole() {
  appState = await api("/api/state");
  $("#patientSelect").innerHTML = appState.patients.map(p => `<option value="${escapeHtml(p.pid)}">${escapeHtml(p.pid)} — ${escapeHtml(p.identity.name)}</option>`).join("");
  renderPatients();
  renderRecallsAndAudit();
  await loadModels();
  await loadRealCases();
  updateSmartSelection();
  $("#datasetSelect").addEventListener("change", updateSmartSelection);
  $("#runRealCaseBtn").addEventListener("click", runRealValidation);
  $("#generateBtn").addEventListener("click", generateAdvice);
  $("#resetBtn").addEventListener("click", resetDemo);
  $$("[data-change]").forEach(button => button.addEventListener("click", () => applyChange(button.dataset.change)));
  document.addEventListener("click", async (event) => {
    const ack = event.target?.dataset?.ack;
    if (!ack) return;
    await post("/api/recalls/ack", { recall_id: ack, now: 7 });
    await refreshState();
  });
  $("#patientSelect").addEventListener("change", renderPatients);
}

initConsole().catch(error => renderError($("#adviceOutput"), error));
