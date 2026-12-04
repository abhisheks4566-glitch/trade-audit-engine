const state = { bundleId: null, data: null };
const DOC_NAMES = { CI: "Commercial Invoice", BL: "Bill of Lading", PL: "Packing List", COO: "Certificate of Origin" };

function esc(val) {
  return String(val ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

window.showView = function (viewId) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.getElementById(viewId)?.classList.add("active");
  document.querySelectorAll(".nav-link").forEach((b) => b.classList.remove("active"));
  if (viewId === "view-home") document.getElementById("nav-home")?.classList.add("active");
  if (viewId === "view-upload") document.getElementById("nav-upload")?.classList.add("active");
  if (viewId === "view-report") document.getElementById("nav-report")?.classList.add("active");
  window.scrollTo({ top: 0, behavior: "smooth" });
};

["ci", "bl", "pl", "coo"].forEach((key) => {
  const input = document.getElementById(`file-${key}`);
  const label = document.getElementById(`name-${key}`);
  input?.addEventListener("change", () => {
    const file = input.files[0];
    if (file) {
      label.textContent = file.name;
      input.closest(".dropzone").classList.add("has-file");
    } else {
      label.textContent = "Select PDF file...";
      input.closest(".dropzone").classList.remove("has-file");
    }
  });
});

document.querySelectorAll(".subtab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".subtab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".subpanel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.panel)?.classList.add("active");
  });
});

function getOptionalLC() {
  const lc = {};
  const fields = {
    lc_number: document.getElementById("lc-number").value.trim(),
    latest_shipment_date: document.getElementById("lc-date").value.trim(),
    port_of_loading: document.getElementById("lc-port").value.trim(),
    country_of_origin: document.getElementById("lc-origin").value.trim(),
    currency: document.getElementById("lc-currency").value.trim().toUpperCase(),
  };
  const amt = document.getElementById("lc-amount").value.trim();
  if (amt) lc.lc_amount = parseFloat(amt);
  Object.entries(fields).forEach(([k, v]) => { if (v) lc[k] = v; });
  return lc;
}

document.getElementById("bundle-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const errEl = document.getElementById("form-error");
  const btn = document.getElementById("run-btn");
  errEl.textContent = "";
  btn.disabled = true;
  btn.textContent = "Processing Bundle...";
  try {
    const fd = new FormData();
    for (const key of ["ci", "bl", "pl", "coo"]) {
      const file = document.getElementById(`file-${key}`).files[0];
      if (!file) throw new Error(`Please attach a PDF for ${key.toUpperCase()}.`);
      fd.append(key, file);
    }
    const lc = getOptionalLC();
    if (Object.keys(lc).length > 0) fd.append("lc_terms", JSON.stringify(lc));

    const upRes = await fetch("/api/bundles", { method: "POST", body: fd });
    if (!upRes.ok) throw new Error((await upRes.json().catch(() => ({}))).detail || "Upload failed.");
    const { bundle_id } = await upRes.json();
    state.bundleId = bundle_id;

    const procRes = await fetch(`/api/bundles/${bundle_id}/process`, { method: "POST" });
    if (!procRes.ok) throw new Error((await procRes.json().catch(() => ({}))).detail || "Audit failed.");
    state.data = await procRes.json();

    renderReport(state.data);
    document.getElementById("nav-report").disabled = false;
    showView("view-report");
  } catch (err) {
    errEl.textContent = err.message || "Unexpected error.";
  } finally {
    btn.disabled = false;
    btn.textContent = "Run Compliance Audit →";
  }
});

function statusTag(status) {
  if (status === "CRITICAL") return `<span class="tag tag-critical">CRITICAL</span>`;
  if (status === "ALIGNED") return `<span class="tag">ALIGNED</span>`;
  if (status === "WARNING") return `<span class="tag">WARNING</span>`;
  if (status === "MISSING_DATA") return `<span class="tag tag-muted">MISSING DATA</span>`;
  return `<span class="tag tag-muted">LC OMITTED</span>`;
}

function renderReport(data) {
  document.getElementById("report-bundle-tag").textContent = `BUNDLE ${data.bundle_id}`;
  document.getElementById("telemetry-line").textContent =
    `Completed in ${data.elapsed_seconds.toFixed(3)}s · ${data.extraction_engine} · ${data.r8_engine}`;

  document.getElementById("kpi-status").textContent = data.status;
  document.getElementById("kpi-critical").textContent = data.summary.critical;
  document.getElementById("kpi-warnings").textContent = data.summary.warnings;
  document.getElementById("kpi-rules").textContent = `${data.summary.rules_enforced} / 8`;

  document.getElementById("matrix-body").innerHTML = data.matrix.map((row) => `
    <tr class="${row.status === "CRITICAL" ? "row-highlight" : ""}">
      <td><strong>${esc(row.rule_id)} · ${esc(row.rule_name)}</strong></td>
      <td>${esc(row.CI)}</td>
      <td>${esc(row.BL)}</td>
      <td>${esc(row.PL)}</td>
      <td>${esc(row.COO)}</td>
      <td>${statusTag(row.status)}</td>
    </tr>
  `).join("");

  const fCont = document.getElementById("findings-container");
  if (!data.findings.length) {
    fCont.innerHTML = `<div class="panel"><span class="tag">ALL CLEAR</span> No discrepancies detected across evaluated rules.</div>`;
  } else {
    fCont.innerHTML = data.findings.map((f) => `
      <div class="finding-item ${f.status === "CRITICAL" ? "is-critical" : ""}">
        <div class="finding-top">
          <strong>${esc(f.rule_id)} · ${esc(f.rule_name)} (${esc(f.field_name)})</strong>
          <span class="tag ${f.decision === "CONFIRMED" ? "tag-critical" : ""}">Decision: ${esc(f.decision)}</span>
        </div>
        <p class="finding-desc">${esc(f.explanation)}</p>
        <div class="finding-json">${esc(JSON.stringify(f.values))}</div>
        <div class="review-row">
          <input type="text" class="remark-input" placeholder="Auditor note..." value="${esc(f.remark)}" />
          <button class="btn btn-white btn-sm" onclick="submitReview('${esc(f.finding_id)}', 'CONFIRMED', this)">Confirm</button>
          <button class="btn btn-outline btn-sm" onclick="submitReview('${esc(f.finding_id)}', 'DISMISSED', this)">Dismiss</button>
        </div>
      </div>
    `).join("");
  }

  document.getElementById("fields-editor").innerHTML = data.documents.map((d) => `
    <div class="doc-card">
      <h4>${esc(d.doc_type)} — ${esc(DOC_NAMES[d.doc_type] || d.doc_type)}</h4>
      ${d.fields.map((fld) => `
        <div class="field-item">
          <label>
            <span>${esc(fld.name)}</span>
            <span>${fld.edited_by_human ? "Edited" : Math.round(fld.confidence * 100) + "%"}</span>
          </label>
          <div class="field-input-row">
            <input type="text" id="fld-${esc(fld.field_id)}" value="${esc(fld.normalised_value)}" />
            <button class="btn btn-outline btn-sm" onclick="saveField('${esc(fld.field_id)}', this)">Save</button>
          </div>
        </div>
      `).join("")}
    </div>
  `).join("");

  document.getElementById("download-pdf-btn").href = `/api/bundles/${data.bundle_id}/report`;
  document.getElementById("provenance-list").innerHTML = data.documents.map((d) => `
    <div class="prov-card">
      <strong>${esc(d.doc_type)} · ${esc(d.original_filename)}</strong>
      <div class="prov-hash">SHA-256: ${esc(d.sha256)}</div>
    </div>
  `).join("");
}

window.saveField = async function (fieldId, btn) {
  const input = document.getElementById(`fld-${fieldId}`);
  const orig = btn.textContent;
  btn.textContent = "...";
  try {
    const res = await fetch(`/api/fields/${fieldId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value: input.value }),
    });
    if (!res.ok) throw new Error();
    const out = await res.json();
    input.value = out.normalised_value;
    btn.textContent = "Saved";
    setTimeout(() => (btn.textContent = orig), 1000);
  } catch {
    btn.textContent = "Error";
  }
};

window.submitReview = async function (findingId, decision, btn) {
  const card = btn.closest(".finding-item");
  const remark = card.querySelector(".remark-input").value;
  try {
    const res = await fetch(`/api/findings/${findingId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, remark }),
    });
    if (!res.ok) throw new Error();
    const refreshed = await fetch(`/api/bundles/${state.bundleId}`);
    state.data = await refreshed.json();
    renderReport(state.data);
  } catch {
    alert("Could not save review.");
  }
};

document.getElementById("reaudit-btn")?.addEventListener("click", async () => {
  if (!state.bundleId) return;
  const btn = document.getElementById("reaudit-btn");
  btn.disabled = true;
  btn.textContent = "Re-Running...";
  try {
    const res = await fetch(`/api/bundles/${state.bundleId}/process?re_audit_only=true`, { method: "POST" });
    state.data = await res.json();
    renderReport(state.data);
    document.querySelector('[data-panel="panel-matrix"]')?.click();
  } finally {
    btn.disabled = false;
    btn.textContent = "Re-Run Audit";
  }
});
