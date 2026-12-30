renderLayout("/data");

function renderCatalog(data) {
  const host = document.getElementById("datasetCatalog");
  host.innerHTML = data.datasets.map(dataset => `
    <article class="dataset-row">
      <div>
        <h2>${escapeHtml(dataset.name)}</h2>
        <div class="status-line"><span class="pill neutral">${escapeHtml(dataset.access)}</span><span>${escapeHtml(dataset.size)}</span></div>
      </div>
      <div>
        <p><strong>Use:</strong> ${escapeHtml(dataset.use)}</p>
        <p><strong>Licence:</strong> ${escapeHtml(dataset.license)}<br><strong>Limitations:</strong> ${escapeHtml(dataset.limitations)}</p>
        <p class="help">${escapeHtml(dataset.citation)}</p>
      </div>
      <div class="button-row" style="align-content:start">
        <a class="button" href="${escapeHtml(dataset.page_url)}" target="_blank" rel="noopener">Project page</a>
        <a class="button" href="${escapeHtml(dataset.zip_url)}" target="_blank" rel="noopener">${dataset.id === "mimic-iv-demo-2.2" ? "Direct ZIP" : "Download/source"}</a>
        ${dataset.id === "mimic-iv-demo-2.2" && data.mimic_validation.zip.present ? '<a class="button primary" href="/api/datasets/file/mimic-zip">Download local ZIP copy</a>' : ""}
      </div>
    </article>`).join("");
}

function renderValidation(data) {
  const validation = data.mimic_validation;
  const rows = validation.required_files.map(row => `
    <tr>
      <td class="mono">${escapeHtml(row.file)}</td>
      <td>${row.valid ? '<span class="validation-ok">valid</span>' : '<span class="validation-bad">missing or invalid</span>'}</td>
      <td class="numeric">${fmtNumber(row.size_bytes, 0)}</td>
      <td class="hash-text mono">${escapeHtml(row.actual_sha256 || "—")}</td>
      <td class="hash-text mono">${escapeHtml(row.official_sha256 || "—")}</td>
    </tr>`).join("");
  const zip = validation.zip;
  document.getElementById("validationTable").innerHTML = `
    <div class="status-line">
      <span class="pill ${validation.valid ? "allow" : "freeze"}">${validation.valid ? "required files valid" : "validation incomplete"}</span>
      <span>official checksums: <a href="${validation.sha256sums_url}" target="_blank" rel="noopener">SHA256SUMS.txt</a></span>
    </div>
    <table>
      <thead><tr><th>File</th><th>Status</th><th class="numeric">Bytes</th><th>Actual SHA-256</th><th>Official SHA-256</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <h3>Full ZIP archive</h3>
    <dl class="key-value">
      <dt>Present</dt><dd>${zip.present ? "yes" : "no"}</dd>
      <dt>Integrity</dt><dd>${zip.present ? (zip.zip_integrity_ok ? '<span class="validation-ok">ZIP archive passes integrity test</span>' : '<span class="validation-bad">ZIP integrity failed</span>') : "not downloaded"}</dd>
      <dt>Entries</dt><dd>${zip.entries ?? "—"}</dd>
      <dt>SHA-256</dt><dd class="hash-text mono">${escapeHtml(zip.actual_sha256 || "—")}</dd>
    </dl>`;
}

async function loadData() {
  const status = document.getElementById("dataStatus");
  try {
    const data = await api("/api/datasets");
    renderCatalog(data);
    renderValidation(data);
    status.textContent = "validation current";
  } catch (error) {
    document.getElementById("datasetCatalog").innerHTML = `<div class="decision-banner freeze"><span>Dataset catalogue unavailable</span><small>${escapeHtml(error.message)}</small></div>`;
    document.getElementById("validationTable").innerHTML = "";
    status.textContent = "validation failed";
  }
}

async function download(includeZip, button) {
  setBusy(button, true, includeZip ? "Downloading ZIP" : "Downloading");
  const status = document.getElementById("dataStatus");
  try {
    const result = await post("/api/datasets/download", { include_zip: includeZip });
    status.textContent = result.valid ? "required files valid" : "download finished but validation is incomplete";
    await loadData();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    setBusy(button, false);
  }
}

function initDataPage() {
  document.getElementById("downloadRequiredBtn").addEventListener("click", event => download(false, event.currentTarget));
  document.getElementById("downloadZipBtn").addEventListener("click", event => download(true, event.currentTarget));
  document.getElementById("reloadDataBtn").addEventListener("click", loadData);
  loadData();
}

initDataPage();
