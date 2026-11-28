import socket
import sys
import threading
import time
from pathlib import Path

# Ensure root folder is on Python path when Streamlit Cloud runs ui/app.py
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import uvicorn
from backend.main import app as fastapi_app


def _ensure_backend_running():
    """Starts FastAPI in a background thread if port 8000 is not already listening."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", 8000)) == 0:
            return

    def _run_api():
        uvicorn.run(fastapi_app, host="127.0.0.1", port=8000, log_level="warning")

    threading.Thread(target=_run_api, daemon=True).start()

    for _ in range(30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", 8000)) == 0:
                break
        time.sleep(1)


_ensure_backend_running()

import json
import time
from pathlib import Path
import requests
import streamlit as st
from PIL import Image

API_BASE = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="AEGIS LC • Autonomous Trade Finance Document Audit Engine",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Matte Black, Silver-Gray & Burnished Gold Styling
st.markdown(
    """
    <style>
    [data-testid="stSidebar"], [data-testid="collapsedControl"] {
        display: none !important;
    }
    .stApp {
        background-color: #09090B;
        color: #E4E4E7;
    }
    .block-container {
        max-width: 1080px;
        margin: 1.8rem auto 2.5rem auto;
        padding: 2.4rem 2.8rem 2.2rem 2.8rem;
        background-color: #0E0E11;
        border: 1px solid #27272A;
        border-radius: 14px;
        box-shadow: 0 24px 60px rgba(0, 0, 0, 0.7);
    }

    /* Step Indicator Bar */
    .step-bar {
        display: flex;
        justify-content: center;
        gap: 28px;
        margin-bottom: 1.8rem;
        padding-bottom: 1rem;
        border-bottom: 1px solid #1F1F24;
        font-size: 0.80rem;
        letter-spacing: 0.7px;
        text-transform: uppercase;
    }
    .step-active {
        color: #D4AF37;
        font-weight: 700;
    }
    .step-inactive {
        color: #52525B;
        font-weight: 500;
    }

    /* Landing Hero */
    .hero-wrap {
        text-align: center;
        padding: 0.6rem 1rem 1.4rem 1rem;
    }
    .hero-eyebrow {
        font-size: 0.78rem;
        letter-spacing: 1.6px;
        text-transform: uppercase;
        color: #D4AF37;
        font-weight: 600;
        margin-bottom: 10px;
    }
    .hero-title {
        font-size: 2.25rem;
        font-weight: 700;
        color: #FAFAFA;
        line-height: 1.22;
        letter-spacing: -0.3px;
        margin: 0 auto 14px auto;
    }
    .hero-gold { color: #D4AF37; }
    .hero-desc {
        max-width: 760px;
        margin: 0 auto;
        font-size: 0.98rem;
        line-height: 1.65;
        color: #A1A1AA;
    }

    /* How It Works Cards on Landing Page */
    .arch-card {
        background-color: #121216;
        border: 1px solid #27272A;
        border-top: 2px solid #D4AF37;
        border-radius: 10px;
        padding: 18px 18px;
        height: 100%;
    }
    .arch-step {
        font-size: 0.74rem;
        text-transform: uppercase;
        letter-spacing: 1px;
        color: #D4AF37;
        font-weight: 700;
        margin-bottom: 6px;
    }
    .arch-heading {
        font-size: 1.02rem;
        font-weight: 600;
        color: #FAFAFA;
        margin-bottom: 8px;
    }
    .arch-body {
        font-size: 0.85rem;
        line-height: 1.55;
        color: #A1A1AA;
    }

    /* Page 2 Upload Cards */
    .upload-card-title {
        font-size: 0.96rem;
        font-weight: 600;
        color: #D4AF37;
        margin-bottom: 2px;
    }
    .upload-card-hint {
        font-size: 0.78rem;
        color: #71717A;
        margin-bottom: 8px;
    }
    div[data-testid="stFileUploader"] {
        background-color: #121216;
        border: 1px solid #27272A;
        border-radius: 10px;
        padding: 10px 12px;
    }
    div[data-testid="stFileUploader"]:hover {
        border-color: #D4AF37;
    }

    /* Burnished Gold Primary Button */
    div.stButton > button[kind="primary"] {
        background-color: #D4AF37 !important;
        color: #09090B !important;
        font-weight: 700 !important;
        border: none !important;
        border-radius: 8px !important;
        padding: 0.65rem 1.5rem !important;
        font-size: 0.96rem !important;
        letter-spacing: 0.2px;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #E2BE48 !important;
    }

    /* KPI Strip & Trace Box */
    .kpi-box {
        background-color: #121216;
        border: 1px solid #27272A;
        border-radius: 8px;
        padding: 13px 16px;
    }
    .kpi-title {
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.8px;
        color: #A1A1AA;
    }
    .kpi-num {
        font-size: 1.28rem;
        font-weight: 700;
        color: #FAFAFA;
        margin-top: 3px;
    }
    .txt-gold { color: #D4AF37; }
    .txt-red { color: #F87171; }
    .txt-green { color: #34D399; }

    .trace-box {
        background-color: #121216;
        border: 1px solid #27272A;
        border-left: 3px solid #D4AF37;
        border-radius: 8px;
        padding: 12px 16px;
        margin-bottom: 16px;
        font-size: 0.83rem;
        color: #D4D4D8;
    }

    /* Cross-Document Matrix */
    .matrix-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.85rem;
        background-color: #121216;
        border: 1px solid #27272A;
        border-radius: 8px;
        overflow: hidden;
    }
    .matrix-table th {
        background-color: #18181D;
        color: #D4AF37;
        text-align: left;
        padding: 11px 13px;
        border-bottom: 1px solid #27272A;
        font-size: 0.74rem;
        text-transform: uppercase;
        letter-spacing: 0.7px;
    }
    .matrix-table td {
        padding: 10px 13px;
        border-bottom: 1px solid #1E1E24;
        color: #D4D4D8;
        vertical-align: top;
    }
    .row-fail { background-color: rgba(220, 38, 38, 0.14) !important; }
    .cell-fail { color: #FCA5A5 !important; font-weight: 600; }
    .tag-pass {
        background-color: rgba(16, 185, 129, 0.14);
        color: #34D399;
        border: 1px solid rgba(52, 211, 153, 0.3);
        padding: 2px 8px;
        border-radius: 4px;
        font-size: 0.72rem;
        font-weight: 600;
    }
    .tag-fail {
        background-color: rgba(239, 68, 68, 0.16);
        color: #F87171;
        border: 1px solid rgba(248, 113, 113, 0.38);
        padding: 2px 8px;
        border-radius: 4px;
        font-size: 0.72rem;
        font-weight: 600;
    }
    .tag-muted {
        background-color: #18181D;
        color: #A1A1AA;
        border: 1px solid #27272A;
        padding: 2px 8px;
        border-radius: 4px;
        font-size: 0.72rem;
    }

    /* Finding Cards */
    .alert-crit {
        background-color: #161113;
        border: 1px solid #4C1D24;
        border-left: 4px solid #EF4444;
        padding: 13px 16px;
        border-radius: 6px;
        margin-bottom: 10px;
    }
    .alert-warn {
        background-color: #171510;
        border: 1px solid #4A3B18;
        border-left: 4px solid #D4AF37;
        padding: 13px 16px;
        border-radius: 6px;
        margin-bottom: 10px;
    }
    .footer-note {
        text-align: center;
        font-size: 0.76rem;
        color: #71717A;
        margin-top: 2rem;
        padding-top: 1rem;
        border-top: 1px solid #1F1F24;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Initialize multi-page navigation state
if "page" not in st.session_state:
    st.session_state["page"] = "overview"

page = st.session_state["page"]

# Top 3-Step Navigation Progress Bar
s1_cls = "step-active" if page == "overview" else "step-inactive"
s2_cls = "step-active" if page == "upload" else "step-inactive"
s3_cls = "step-active" if page == "results" else "step-inactive"

st.markdown(
    f"""
    <div class="step-bar">
        <span class="{s1_cls}">01 &bull; System Overview</span>
        <span class="step-inactive">&rarr;</span>
        <span class="{s2_cls}">02 &bull; Document Ingestion</span>
        <span class="step-inactive">&rarr;</span>
        <span class="{s3_cls}">03 &bull; Verification &amp; Report</span>
    </div>
    """,
    unsafe_allow_html=True,
)


# ==============================================================================
# PAGE 1: EXECUTIVE LANDING PAGE (WHAT WE DO & HOW IT WORKS)
# ==============================================================================
if page == "overview":
    st.markdown(
        """
        <div class="hero-wrap">
            <div class="hero-eyebrow">ICC UCP 600 Compliance &bull; Air-Gapped Trade Finance Intelligence</div>
            <h1 class="hero-title">Autonomous Trade Finance <span class="hero-gold">Document<br/>Audit &amp; Discrepancy Engine</span></h1>
            <p class="hero-desc">
                An on-premise compliance verification platform designed for trade finance teams. Upload a four-document
                Letter of Credit bundle to detect HS commodity code mismatches, weight variances, late shipments, and
                entity discrepancies in seconds—without sending sensitive commercial records to external cloud APIs.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.write("")
    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        st.markdown(
            """
            <div class="arch-card">
                <div class="arch-step">Stage 01 &bull; Visual Extraction</div>
                <div class="arch-heading">Fine-Tuned VLM Parsing</div>
                <div class="arch-body">
                    A domain-adapted <b>Florence-2</b> Vision-Language Model reads scanned Commercial Invoices, Bills of Lading,
                    Packing Lists, and Certificates of Origin directly into structured schemas with SHA-256 file provenance.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            """
            <div class="arch-card">
                <div class="arch-step">Stage 02 &bull; Deterministic Audit</div>
                <div class="arch-heading">UCP 600 Rule Engine (R1–R7)</div>
                <div class="arch-body">
                    Cross-verifies HS commodity codes, gross and net weight tolerances, shipment deadlines, ports of loading,
                    country of origin, and Letter of Credit monetary ceilings with zero hallucination risk.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            """
            <div class="arch-card">
                <div class="arch-step">Stage 03 &bull; Semantic &amp; Sign-Off</div>
                <div class="arch-heading">Local SLM &amp; PDF Certificate</div>
                <div class="arch-body">
                    A local <b>Qwen2.5-3B</b> Small Language Model reconciles legal entity abbreviations and goods descriptions
                    (Rule R8), producing an interactive audit matrix and downloadable compliance certificate.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.write("")
    st.write("")
    _, cta_col, _ = st.columns([1.3, 1.2, 1.3])
    with cta_col:
        if st.button("Proceed to Document Upload →", type="primary", use_container_width=True):
            st.session_state["page"] = "upload"
            st.rerun()

    st.markdown(
        '<div class="footer-note">100% Local Host Execution • Zero Outbound Cloud Calls • Preliminary Review Indicator Only</div>',
        unsafe_allow_html=True,
    )
    st.stop()


# ==============================================================================
# PAGE 2: DOCUMENT INGESTION & STIPULATIONS WORKBENCH
# ==============================================================================
if page == "upload":
    nav_l, nav_r = st.columns([4, 1.2])
    with nav_l:
        st.markdown("### Upload Letter of Credit Document Bundle")
        st.caption("Attach all four mandatory trade instruments below (PDF, PNG, or JPG) to initiate cross-document verification.")
    with nav_r:
        if st.button("← Back to Overview", use_container_width=True):
            st.session_state["page"] = "overview"
            st.rerun()

    st.write("")
    row1_left, row1_right = st.columns(2, gap="medium")
    with row1_left:
        st.markdown('<div class="upload-card-title">01 • Commercial Invoice</div>', unsafe_allow_html=True)
        st.markdown('<div class="upload-card-hint">Verifies seller, buyer, HS code, gross weight, and billed value.</div>', unsafe_allow_html=True)
        f_inv = st.file_uploader("Commercial Invoice", type=["pdf", "png", "jpg", "jpeg"], key="u_inv", label_visibility="collapsed")
    with row1_right:
        st.markdown('<div class="upload-card-title">02 • Bill of Lading</div>', unsafe_allow_html=True)
        st.markdown('<div class="upload-card-hint">Verifies shipper, consignee, port of loading, and shipped-on-board date.</div>', unsafe_allow_html=True)
        f_bol = st.file_uploader("Bill of Lading", type=["pdf", "png", "jpg", "jpeg"], key="u_bol", label_visibility="collapsed")

    st.write("")
    row2_left, row2_right = st.columns(2, gap="medium")
    with row2_left:
        st.markdown('<div class="upload-card-title">03 • Packing List</div>', unsafe_allow_html=True)
        st.markdown('<div class="upload-card-hint">Verifies package count, net vs. gross weight ratio, and cargo specs.</div>', unsafe_allow_html=True)
        f_pkl = st.file_uploader("Packing List", type=["pdf", "png", "jpg", "jpeg"], key="u_pkl", label_visibility="collapsed")
    with row2_right:
        st.markdown('<div class="upload-card-title">04 • Certificate of Origin</div>', unsafe_allow_html=True)
        st.markdown('<div class="upload-card-hint">Verifies exporter identity, HS classification, and origin country.</div>', unsafe_allow_html=True)
        f_coo = st.file_uploader("Certificate of Origin", type=["pdf", "png", "jpg", "jpeg"], key="u_coo", label_visibility="collapsed")

    st.write("")
    with st.expander("Optional LC Stipulations & Audit Rules (R1–R8)"):
        lc1, lc2, lc3 = st.columns(3)
        with lc1:
            lc_num = st.text_input("LC Reference Number", placeholder="e.g., LC-2026-90481")
            lc_amt = st.number_input("LC Max Amount (USD)", min_value=0.0, value=0.0, step=500.0)
        with lc2:
            lc_ship = st.text_input("Latest Shipment Date", placeholder="YYYY-MM-DD")
            lc_pol = st.text_input("Port of Loading", placeholder="e.g., Nhava Sheva, India")
        with lc3:
            lc_origin = st.text_input("Country of Origin", placeholder="e.g., India")
            role = st.selectbox("Auditor Role", ["Senior Compliance Auditor", "Trade Finance Officer"])

        st.divider()
        rc1, rc2, rc3, rc4 = st.columns(4)
        chk_r1 = rc1.checkbox("R1: HS Code", value=True)
        chk_r2 = rc1.checkbox("R2: Gross Weight", value=True)
        chk_r3 = rc2.checkbox("R3: Net ≤ Gross", value=True)
        chk_r4 = rc2.checkbox("R4: Ship Date", value=True)
        chk_r5 = rc3.checkbox("R5: Port Match", value=True)
        chk_r6 = rc3.checkbox("R6: Origin Match", value=True)
        chk_r7 = rc4.checkbox("R7: LC Amount", value=True)
        chk_r8 = rc4.checkbox("R8: Entity & Goods", value=True)

        enabled_rules = {
            r for r, flag in [
                ("R1", chk_r1), ("R2", chk_r2), ("R3", chk_r3), ("R4", chk_r4),
                ("R5", chk_r5), ("R6", chk_r6), ("R7", chk_r7), ("R8", chk_r8),
            ] if flag
        }
        st.session_state["enabled_rules"] = enabled_rules
        st.session_state["active_role"] = role

    st.write("")
    _, btn_center, _ = st.columns([1.3, 1.2, 1.3])
    with btn_center:
        run_clicked = st.button("Run Audit →", type="primary", use_container_width=True)

    if run_clicked:
        if not all([f_inv, f_bol, f_pkl, f_coo]):
            st.warning("Please attach all four trade documents before starting the audit.")
        else:
            active_role = st.session_state.get("active_role", "Senior Compliance Auditor")
            files = {
                "commercial_invoice": (f_inv.name, f_inv.getvalue(), f_inv.type or "application/octet-stream"),
                "bill_of_lading": (f_bol.name, f_bol.getvalue(), f_bol.type or "application/octet-stream"),
                "packing_list": (f_pkl.name, f_pkl.getvalue(), f_pkl.type or "application/octet-stream"),
                "certificate_of_origin": (f_coo.name, f_coo.getvalue(), f_coo.type or "application/octet-stream"),
            }
            data = {
                "lc_number": lc_num,
                "latest_shipment_date": lc_ship,
                "port_of_loading": lc_pol,
                "country_of_origin": lc_origin,
                "actor": active_role,
            }
            if lc_amt > 0:
                data["lc_amount"] = lc_amt

            # Live step-by-step execution status showing how the engine works
            with st.status("Executing Autonomous Trade Audit Pipeline...", expanded=True) as status_box:
                st.write("1️⃣ Computing SHA-256 cryptographic hashes & ingesting 4 trade documents...")
                up_resp = requests.post(f"{API_BASE}/api/bundles", files=files, data=data, timeout=60)
                if up_resp.status_code != 201:
                    status_box.update(label="Ingestion failed", state="error")
                    st.error(up_resp.text)
                    st.stop()

                b_id = up_resp.json()["bundle_id"]
                st.write("2️⃣ Running fine-tuned **Florence-2** VLM to extract structured fields from document pixels...")
                st.write("3️⃣ Evaluating deterministic UCP 600 rules (**R1–R7**) & local **Qwen2.5-3B** semantic alignment (**R8**)...")
                t0 = time.time()
                proc_resp = requests.post(
                    f"{API_BASE}/api/bundles/{b_id}/process",
                    params={"actor": active_role},
                    timeout=600,
                )
                elapsed = round(time.time() - t0, 2)

                if proc_resp.status_code == 200:
                    st.write(f"4️⃣ Audit complete in **{elapsed}s** — generating cross-verification matrix.")
                    status_box.update(label="Audit Complete", state="complete")
                    st.session_state["active_bundle_id"] = b_id
                    st.session_state["last_elapsed_sec"] = elapsed
                    st.session_state["page"] = "results"
                    st.rerun()
                else:
                    status_box.update(label="Audit processing failed", state="error")
                    st.error(proc_resp.text)

    st.markdown(
        '<div class="footer-note">All processing executes locally on host hardware • Preliminary compliance indicators only.</div>',
        unsafe_allow_html=True,
    )
    st.stop()


# ==============================================================================
# PAGE 3: VERIFICATION RESULTS, HOW-IT-WORKED TRACE, INSPECTOR & PDF EXPORT
# ==============================================================================
active_id = st.session_state.get("active_bundle_id")
if not active_id:
    st.session_state["page"] = "upload"
    st.rerun()

resp = requests.get(f"{API_BASE}/api/bundles/{active_id}/findings", timeout=30)
if resp.status_code != 200:
    st.error("Unable to retrieve bundle record from backend.")
    st.stop()

payload = resp.json()
bundle_info = payload["bundle"]
documents = payload["documents"]
all_findings = payload["findings"]

role = st.session_state.get("active_role", "Senior Compliance Auditor")
enabled_rules = st.session_state.get("enabled_rules", {"R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"})
findings = [f for f in all_findings if f["rule_id"] in enabled_rules]
elapsed_sec = st.session_state.get("last_elapsed_sec", "—")

doc_field_map = {d["doc_type"]: {f["name"]: f["normalised_value"] for f in d["fields"]} for d in documents}
crit_count = sum(1 for f in findings if f["severity"] == "CRITICAL")
warn_count = sum(1 for f in findings if f["severity"] == "WARNING")
violated_rules = {f["rule_id"] for f in findings if f["severity"] in ("CRITICAL", "WARNING")}

# Top Navigation Strip
top_l, top_r = st.columns([3.8, 1.5])
with top_l:
    st.markdown(f"### Compliance Audit Dossier &bull; <span style='color:#D4AF37;'>{active_id}</span>", unsafe_allow_html=True)
with top_r:
    if st.button("← Audit Another Bundle", use_container_width=True):
        st.session_state.pop("active_bundle_id", None)
        st.session_state["page"] = "upload"
        st.rerun()

# Concise Execution Pipeline Summary (Explains how the result was produced)
st.markdown(
    f"""
    <div class="trace-box">
        <b style="color:#D4AF37;">Pipeline Execution Summary ({elapsed_sec}s):</b>
        4 documents hashed (SHA-256) &rarr; Optical fields parsed via local <b>Florence-2</b> VLM &rarr;
        Cross-checked across deterministic rules <b>R1–R7</b> &amp; contextual <b>Qwen2.5-3B</b> entity check (<b>R8</b>).
    </div>
    """,
    unsafe_allow_html=True,
)

# KPI Row
k1, k2, k3, k4 = st.columns(4)
with k1:
    st.markdown(f'<div class="kpi-box"><div class="kpi-title">Workflow Status</div><div class="kpi-num txt-gold">{bundle_info["status"]}</div></div>', unsafe_allow_html=True)
with k2:
    c_cls = "txt-red" if crit_count > 0 else "txt-green"
    st.markdown(f'<div class="kpi-box"><div class="kpi-title">Critical Discrepancies</div><div class="kpi-num {c_cls}">{crit_count}</div></div>', unsafe_allow_html=True)
with k3:
    w_cls = "txt-gold" if warn_count > 0 else "txt-green"
    st.markdown(f'<div class="kpi-box"><div class="kpi-title">Semantic / Warning Alerts</div><div class="kpi-num {w_cls}">{warn_count}</div></div>', unsafe_allow_html=True)
with k4:
    st.markdown(f'<div class="kpi-box"><div class="kpi-title">Rules Enforced</div><div class="kpi-num">{len(enabled_rules)} / 8</div></div>', unsafe_allow_html=True)

st.write("")

tab_matrix, tab_inspector, tab_cert = st.tabs(
    [
        "Cross-Document Matrix & Findings",
        "Document Scan & Field Correction",
        "Export Compliance Certificate",
    ]
)

with tab_matrix:
    inv_f = doc_field_map.get("commercial_invoice", {})
    bol_f = doc_field_map.get("bill_of_lading", {})
    pkl_f = doc_field_map.get("packing_list", {})
    coo_f = doc_field_map.get("certificate_of_origin", {})

    matrix_rows = [
        ("R1", "HS Commodity Code", inv_f.get("hs_code", "—"), bol_f.get("hs_code", "—"), pkl_f.get("hs_code", "—"), coo_f.get("hs_code", "—")),
        ("R2", "Gross Weight", inv_f.get("gross_weight", "—"), bol_f.get("gross_weight", "—"), pkl_f.get("gross_weight", "—"), "N/A"),
        ("R3", "Net Weight", "N/A", "N/A", pkl_f.get("net_weight", "—"), "N/A"),
        ("R4", "Shipped / Issue Date", inv_f.get("invoice_date", "—"), bol_f.get("shipped_date", "—"), "N/A", coo_f.get("issue_date", "—")),
        ("R5", "Port of Loading", "N/A", bol_f.get("port_of_loading", "—"), "N/A", "N/A"),
        ("R6", "Country of Origin", "N/A", "N/A", "N/A", coo_f.get("country_of_origin", "—")),
        ("R7", "Invoice Total", f"{inv_f.get('currency', 'USD')} {inv_f.get('total_amount', '—')}", "N/A", "N/A", "N/A"),
        ("R8", "Exporter / Shipper", inv_f.get("seller", "—"), bol_f.get("shipper", "—"), "N/A", coo_f.get("exporter", "—")),
    ]

    html_rows = ""
    for r_id, label, v_inv, v_bol, v_pkl, v_coo in matrix_rows:
        if r_id not in enabled_rules:
            badge = '<span class="tag-muted">DISABLED</span>'
            row_cls, cell_cls = "", ""
        elif r_id in violated_rules:
            badge = f'<span class="tag-fail">MISMATCH ({r_id})</span>'
            row_cls, cell_cls = "row-fail", "cell-fail"
        elif any(f["rule_id"] == r_id and f["severity"] == "NOT_CHECKED" for f in findings):
            badge = '<span class="tag-muted">LC OMITTED</span>'
            row_cls, cell_cls = "", ""
        else:
            badge = '<span class="tag-pass">ALIGNED</span>'
            row_cls, cell_cls = "", ""

        html_rows += f"""
        <tr class="{row_cls}">
            <td><b style="color:#D4AF37;">{r_id}</b> &bull; {label}</td>
            <td class="{cell_cls}">{v_inv}</td>
            <td class="{cell_cls}">{v_bol}</td>
            <td class="{cell_cls}">{v_pkl}</td>
            <td class="{cell_cls}">{v_coo}</td>
            <td>{badge}</td>
        </tr>
        """

    st.markdown(
        f"""
        <table class="matrix-table">
            <thead>
                <tr>
                    <th>Rule &amp; Field</th>
                    <th>Commercial Invoice</th>
                    <th>Bill of Lading</th>
                    <th>Packing List</th>
                    <th>Certificate of Origin</th>
                    <th>Status</th>
                </tr>
            </thead>
            <tbody>{html_rows}</tbody>
        </table>
        """,
        unsafe_allow_html=True,
    )

    st.write("")
    active_flags = [f for f in findings if f["severity"] in ("CRITICAL", "WARNING")]
    if not active_flags:
        st.success("All enforced rules passed with zero discrepancies.")
    else:
        st.markdown("#### Discrepancy Findings & Auditor Sign-Off")
        for f in active_flags:
            box_cls = "alert-crit" if f["severity"] == "CRITICAL" else "alert-warn"
            accent = "#F87171" if f["severity"] == "CRITICAL" else "#D4AF37"
            st.markdown(
                f"""
                <div class="{box_cls}">
                    <span style="color:{accent}; font-weight:700;">[{f['rule_id']}] {f['severity']}</span>
                    &nbsp;&bull;&nbsp; Field: <code>{f['field_name']}</code>
                    &nbsp;&bull;&nbsp; Engine: <b>{f['source']}</b>
                    &nbsp;&bull;&nbsp; Decision: <b style="color:#D4AF37;">{f['decision']}</b>
                    <p style="margin:6px 0 4px 0; color:#E4E4E7;">{f['explanation']}</p>
                    <span style="font-size:0.79rem; color:#A1A1AA;">Compared Values: {json.dumps(f['values'])}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            col_rem, col_ok, col_no = st.columns([3.6, 1, 1])
            remark = col_rem.text_input(
                "Remark",
                value=f.get("remark", ""),
                key=f"rem_{f['finding_id']}",
                label_visibility="collapsed",
                placeholder="Optional auditor note...",
            )
            if col_ok.button("Confirm", key=f"conf_{f['finding_id']}", use_container_width=True):
                requests.post(
                    f"{API_BASE}/api/findings/{f['finding_id']}/review",
                    params={"decision": "CONFIRMED", "remark": remark, "reviewer": role},
                )
                st.rerun()
            if col_no.button("Dismiss", key=f"dism_{f['finding_id']}", use_container_width=True):
                requests.post(
                    f"{API_BASE}/api/findings/{f['finding_id']}/review",
                    params={"decision": "DISMISSED", "remark": remark, "reviewer": role},
                )
                st.rerun()

with tab_inspector:
    doc_titles = {d["doc_type"]: d for d in documents}
    selected_doc_key = st.selectbox(
        "Select Document",
        list(doc_titles.keys()),
        format_func=lambda k: k.replace("_", " ").title(),
    )
    selected_doc = doc_titles[selected_doc_key]
    flagged_fields = {f["field_name"] for f in findings if f["severity"] in ("CRITICAL", "WARNING")}

    left_scan, right_fields = st.columns([1.15, 1])
    with left_scan:
        img_p = Path(selected_doc["file_path"])
        if img_p.exists():
            st.image(Image.open(img_p), use_container_width=True)
        st.caption(f"SHA-256: `{selected_doc['sha256']}`")

    with right_fields:
        st.markdown("**Extracted Schema Fields (Human-in-the-Loop Correction)**")
        for fld in selected_doc["fields"]:
            is_flagged = fld["name"] in flagged_fields or (
                "parties_and_goods" in flagged_fields
                and fld["name"] in ("seller", "shipper", "exporter", "buyer", "consignee", "description")
            )
            prefix = "🔴 " if is_flagged else ""
            c_in, c_btn = st.columns([3.6, 1])
            updated_val = c_in.text_input(
                f"{prefix}{fld['name']}",
                value=fld["normalised_value"],
                key=f"edit_{fld['field_id']}",
            )
            if updated_val != fld["normalised_value"]:
                if c_btn.button("Save", key=f"sv_{fld['field_id']}", use_container_width=True):
                    requests.patch(
                        f"{API_BASE}/api/fields/{fld['field_id']}",
                        params={"new_value": updated_val, "actor": role},
                    )
                    st.rerun()

        st.write("")
        if st.button("Re-Audit With Corrected Fields", type="primary", use_container_width=True):
            with st.spinner("Re-evaluating bundle..."):
                requests.post(
                    f"{API_BASE}/api/bundles/{active_id}/process",
                    params={"re_audit_only": True, "actor": role},
                )
                st.rerun()

with tab_cert:
    st.write("Generate a timestamped PDF compliance certificate containing SHA-256 document hashes, rule verdicts, and auditor remarks.")
    if st.button("Generate Preliminary PDF Report", type="primary"):
        pdf_resp = requests.get(f"{API_BASE}/api/bundles/{active_id}/report", params={"actor": role}, timeout=30)
        if pdf_resp.status_code == 200:
            st.download_button(
                label=f"Download LC_Preliminary_Audit_{active_id}.pdf",
                data=pdf_resp.content,
                file_name=f"LC_Preliminary_Audit_{active_id}.pdf",
                mime="application/pdf",
            )
        else:
            st.error("Failed to generate PDF report.")

st.markdown(
    '<div class="footer-note">Local Air-Gapped Execution • Preliminary compliance indicators do not replace authorized bank officer sign-off.</div>',
    unsafe_allow_html=True,
)