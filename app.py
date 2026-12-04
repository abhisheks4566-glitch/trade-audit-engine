"""
app.py
Presentation-Ready FastAPI Server, 7-Table SQLite Audit Database & ReportLab PDF Exporter.
Run with: uvicorn app:app --reload
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from audit_engine import extract_bundle, normalise_field_value, run_cross_document_audit

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("TRADE_AUDIT_DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = Path(os.getenv("TRADE_AUDIT_DB_PATH", str(DATA_DIR / "trade_audit.db")))
STATIC_DIR = BASE_DIR / "static"


class FieldUpdateRequest(BaseModel):
    value: str = Field(..., description="Updated field value entered by auditor")


class ReviewRequest(BaseModel):
    decision: str = Field(..., pattern="^(CONFIRMED|DISMISSED)$")
    remark: str = Field(default="")
    reviewer: str = Field(default="Compliance Auditor")


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Initializes the 7-table relational SQLite audit schema."""
    conn = get_connection()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS Bundle (
                bundle_id TEXT PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'UPLOADED',
                lc_terms_json TEXT NOT NULL DEFAULT '{}',
                extraction_engine TEXT DEFAULT '',
                r8_engine TEXT DEFAULT '',
                elapsed_seconds REAL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS Document (
                doc_id TEXT PRIMARY KEY,
                bundle_id TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                FOREIGN KEY (bundle_id) REFERENCES Bundle(bundle_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS ExtractedField (
                field_id TEXT PRIMARY KEY,
                doc_id TEXT NOT NULL,
                name TEXT NOT NULL,
                raw_value TEXT NOT NULL DEFAULT '',
                normalised_value TEXT NOT NULL DEFAULT '',
                confidence REAL NOT NULL DEFAULT 1.0,
                edited_by_human INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (doc_id) REFERENCES Document(doc_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS Finding (
                finding_id TEXT PRIMARY KEY,
                bundle_id TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                rule_name TEXT NOT NULL,
                status TEXT NOT NULL,
                severity TEXT NOT NULL,
                field_name TEXT NOT NULL,
                values_json TEXT NOT NULL DEFAULT '{}',
                explanation TEXT NOT NULL,
                FOREIGN KEY (bundle_id) REFERENCES Bundle(bundle_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS Review (
                review_id TEXT PRIMARY KEY,
                finding_id TEXT NOT NULL,
                decision TEXT NOT NULL,
                remark TEXT NOT NULL DEFAULT '',
                reviewer TEXT NOT NULL DEFAULT 'Compliance Auditor',
                reviewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (finding_id) REFERENCES Finding(finding_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS Report (
                report_id TEXT PRIMARY KEY,
                bundle_id TEXT NOT NULL,
                file_path TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (bundle_id) REFERENCES Bundle(bundle_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS AuditLog (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                bundle_id TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.commit()
    finally:
        conn.close()


def log_audit(conn: sqlite3.Connection, bundle_id: str, action: str, details: str = "") -> None:
    conn.execute("INSERT INTO AuditLog (bundle_id, action, details) VALUES (?, ?, ?)", (bundle_id, action, details))


def generate_compliance_pdf(
    output_path: str,
    bundle: Dict[str, Any],
    documents: List[Dict[str, Any]],
    matrix: List[Dict[str, Any]],
    findings: List[Dict[str, Any]],
) -> str:
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(output_path, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("CertTitle", parent=styles["Heading1"], fontSize=15, textColor=colors.HexColor("#111827"), spaceAfter=4)
    sub_style = ParagraphStyle("CertSub", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#4B5563"), spaceAfter=10)
    h2_style = ParagraphStyle("SectionH2", parent=styles["Heading2"], fontSize=11, textColor=colors.HexColor("#111827"), spaceBefore=10, spaceAfter=6)
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=8, leading=10)
    disclaimer_style = ParagraphStyle("Disclaimer", parent=styles["Normal"], fontSize=7.5, textColor=colors.HexColor("#6B7280"), leading=10)

    story = [
        Paragraph("PRELIMINARY ICC UCP 600 TRADE FINANCE COMPLIANCE REPORT", title_style),
        Paragraph(
            f"Bundle ID: {bundle['bundle_id']} | Status: {bundle['status']} | "
            f"Generated (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} | "
            f"Engine: {bundle.get('extraction_engine', 'PyMuPDF')}",
            sub_style,
        ),
        Paragraph("1. Cryptographic Document Provenance (SHA-256)", h2_style),
    ]

    doc_rows = [[Paragraph("Type", cell_style), Paragraph("Filename", cell_style), Paragraph("SHA-256 Digest", cell_style)]]
    for d in documents:
        doc_rows.append([Paragraph(d["doc_type"], cell_style), Paragraph(d["original_filename"], cell_style), Paragraph(d["sha256"], cell_style)])
    t_docs = Table(doc_rows, colWidths=[18 * mm, 56 * mm, 104 * mm])
    t_docs.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t_docs)

    story.append(Paragraph("2. Cross-Document Verification Matrix (Rules R1–R8)", h2_style))
    m_rows = [[
        Paragraph("Rule", cell_style),
        Paragraph("Commercial Inv.", cell_style),
        Paragraph("Bill of Lading", cell_style),
        Paragraph("Packing List", cell_style),
        Paragraph("Cert. of Origin", cell_style),
        Paragraph("Status", cell_style),
    ]]
    for row in matrix:
        m_rows.append([
            Paragraph(f"{row['rule_id']} · {row['rule_name']}", cell_style),
            Paragraph(str(row["CI"]), cell_style),
            Paragraph(str(row["BL"]), cell_style),
            Paragraph(str(row["PL"]), cell_style),
            Paragraph(str(row["COO"]), cell_style),
            Paragraph(str(row["status"]), cell_style),
        ])
    t_mat = Table(m_rows, colWidths=[34 * mm, 30 * mm, 30 * mm, 28 * mm, 30 * mm, 26 * mm])
    t_mat.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F9FAFB")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t_mat)

    story.append(Paragraph("3. Discrepancy Findings & Auditor Sign-Off", h2_style))
    if not findings:
        story.append(Paragraph("No critical discrepancies or warnings detected across evaluated rules.", cell_style))
    else:
        for f in findings:
            decision = f.get("decision", "PENDING")
            remark = f.get("remark", "")
            remark_txt = f" | Note: {remark}" if remark else ""
            story.append(Paragraph(f"[{f['rule_id']} · {f['status']}] {f['explanation']} (Decision: {decision}{remark_txt})", cell_style))
            story.append(Spacer(1, 3))

    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Regulatory Notice: Automated preliminary compliance indicator generated for operational review. "
        "Does not replace formal bank documentary credit examination under ICC UCP 600.",
        disclaimer_style,
    ))
    doc.build(story)
    return output_path


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    (DATA_DIR / "uploads").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "reports").mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="Autonomous Trade Finance Document Audit Engine", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_frontend() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health_check() -> Dict[str, str]:
    return {"status": "ok", "version": "2.0.0"}


def _assemble_bundle_response(conn: sqlite3.Connection, bundle_id: str) -> Dict[str, Any]:
    bundle = conn.execute("SELECT * FROM Bundle WHERE bundle_id = ?", (bundle_id,)).fetchone()
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found.")
    lc_terms = json.loads(bundle["lc_terms_json"] or "{}")
    docs = conn.execute("SELECT * FROM Document WHERE bundle_id = ? ORDER BY doc_type", (bundle_id,)).fetchall()
    documents_out = []
    bundle_fields: Dict[str, Dict[str, str]] = {}
    for d in docs:
        fields = conn.execute("SELECT * FROM ExtractedField WHERE doc_id = ? ORDER BY name", (d["doc_id"],)).fetchall()
        bundle_fields[d["doc_type"]] = {f["name"]: f["normalised_value"] for f in fields}
        documents_out.append({
            "doc_id": d["doc_id"],
            "doc_type": d["doc_type"],
            "original_filename": d["original_filename"],
            "sha256": d["sha256"],
            "fields": [dict(f) for f in fields],
        })
    matrix, _, _ = run_cross_document_audit(bundle_fields, lc_terms)
    finding_rows = conn.execute("SELECT * FROM Finding WHERE bundle_id = ? ORDER BY rule_id", (bundle_id,)).fetchall()
    findings_out = []
    for f in finding_rows:
        rev = conn.execute("SELECT * FROM Review WHERE finding_id = ? ORDER BY reviewed_at DESC LIMIT 1", (f["finding_id"],)).fetchone()
        findings_out.append({
            "finding_id": f["finding_id"],
            "rule_id": f["rule_id"],
            "rule_name": f["rule_name"],
            "status": f["status"],
            "severity": f["severity"],
            "field_name": f["field_name"],
            "values": json.loads(f["values_json"] or "{}"),
            "explanation": f["explanation"],
            "decision": rev["decision"] if rev else "PENDING",
            "remark": rev["remark"] if rev else "",
        })
    critical_count = sum(1 for f in findings_out if f["status"] == "CRITICAL")
    warning_count = sum(1 for f in findings_out if f["status"] in ("WARNING", "MISSING_DATA"))
    aligned_count = sum(1 for row in matrix if row["status"] == "ALIGNED")
    return {
        "bundle_id": bundle["bundle_id"],
        "status": bundle["status"],
        "extraction_engine": bundle["extraction_engine"],
        "r8_engine": bundle["r8_engine"],
        "elapsed_seconds": round(float(bundle["elapsed_seconds"] or 0.0), 3),
        "lc_terms": lc_terms,
        "summary": {"critical": critical_count, "warnings": warning_count, "aligned": aligned_count, "rules_enforced": len(matrix)},
        "matrix": matrix,
        "findings": findings_out,
        "documents": documents_out,
    }


@app.post("/api/bundles")
async def upload_bundle(
    ci: UploadFile = File(...),
    bl: UploadFile = File(...),
    pl: UploadFile = File(...),
    coo: UploadFile = File(...),
    lc_terms: Optional[str] = Form(None),
) -> Dict[str, Any]:
    bundle_id = f"BND-{uuid.uuid4().hex[:8].upper()}"
    upload_dir = DATA_DIR / "uploads" / bundle_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    parsed_lc: Dict[str, Any] = {}
    if lc_terms:
        try:
            parsed_lc = json.loads(lc_terms)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid lc_terms JSON: {exc}")

    conn = get_connection()
    try:
        conn.execute("INSERT INTO Bundle (bundle_id, status, lc_terms_json) VALUES (?, ?, ?)", (bundle_id, "UPLOADED", json.dumps(parsed_lc)))
        for doc_type, upload in {"CI": ci, "BL": bl, "PL": pl, "COO": coo}.items():
            raw_bytes = await upload.read()
            if not raw_bytes:
                raise HTTPException(status_code=400, detail=f"Uploaded file for {doc_type} is empty.")
            digest = hashlib.sha256(raw_bytes).hexdigest()
            safe_name = Path(upload.filename or f"{doc_type}.pdf").name
            dest = upload_dir / f"{doc_type}_{safe_name}"
            dest.write_bytes(raw_bytes)
            doc_id = f"DOC-{uuid.uuid4().hex[:8].upper()}"
            conn.execute(
                "INSERT INTO Document (doc_id, bundle_id, doc_type, original_filename, file_path, sha256) VALUES (?, ?, ?, ?, ?, ?)",
                (doc_id, bundle_id, doc_type, safe_name, str(dest), digest),
            )
        log_audit(conn, bundle_id, "UPLOAD_BUNDLE", "Uploaded 4 trade documents with SHA-256 digests.")
        conn.commit()
    finally:
        conn.close()
    return {"bundle_id": bundle_id, "status": "UPLOADED"}


@app.post("/api/bundles/{bundle_id}/process")
def process_bundle(bundle_id: str, re_audit_only: bool = Query(default=False)) -> Dict[str, Any]:
    t0 = time.perf_counter()
    conn = get_connection()
    try:
        bundle = conn.execute("SELECT * FROM Bundle WHERE bundle_id = ?", (bundle_id,)).fetchone()
        if not bundle:
            raise HTTPException(status_code=404, detail="Bundle not found.")
        docs = conn.execute("SELECT * FROM Document WHERE bundle_id = ?", (bundle_id,)).fetchall()
        lc_terms = json.loads(bundle["lc_terms_json"] or "{}")
        bundle_fields: Dict[str, Dict[str, str]] = {}
        extraction_engine = bundle["extraction_engine"] or ""

        if not re_audit_only:
            doc_paths = {d["doc_type"]: d["file_path"] for d in docs}
            extracted_all, extraction_engine = extract_bundle(doc_paths)
            for d in docs:
                conn.execute("DELETE FROM ExtractedField WHERE doc_id = ?", (d["doc_id"],))
                doc_fields = extracted_all.get(d["doc_type"], {})
                bundle_fields[d["doc_type"]] = {}
                for fname, meta in doc_fields.items():
                    fid = f"FLD-{uuid.uuid4().hex[:8].upper()}"
                    conn.execute(
                        "INSERT INTO ExtractedField (field_id, doc_id, name, raw_value, normalised_value, confidence) VALUES (?, ?, ?, ?, ?, ?)",
                        (fid, d["doc_id"], fname, meta["raw_value"], meta["normalised_value"], meta["confidence"]),
                    )
                    bundle_fields[d["doc_type"]][fname] = meta["normalised_value"]
        else:
            for d in docs:
                rows = conn.execute("SELECT name, normalised_value FROM ExtractedField WHERE doc_id = ?", (d["doc_id"],)).fetchall()
                bundle_fields[d["doc_type"]] = {r["name"]: r["normalised_value"] for r in rows}

        _, findings, r8_engine = run_cross_document_audit(bundle_fields, lc_terms)
        conn.execute("DELETE FROM Finding WHERE bundle_id = ?", (bundle_id,))
        for f in findings:
            finding_id = f"FND-{uuid.uuid4().hex[:8].upper()}"
            conn.execute(
                "INSERT INTO Finding (finding_id, bundle_id, rule_id, rule_name, status, severity, field_name, values_json, explanation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (finding_id, bundle_id, f["rule_id"], f["rule_name"], f["status"], f["severity"], f["field_name"], json.dumps(f["values"]), f["explanation"]),
            )
        elapsed = time.perf_counter() - t0
        new_status = "UNDER_REVIEW" if findings else "COMPLIANT"
        conn.execute(
            "UPDATE Bundle SET status = ?, extraction_engine = ?, r8_engine = ?, elapsed_seconds = ? WHERE bundle_id = ?",
            (new_status, extraction_engine, r8_engine, elapsed, bundle_id),
        )
        log_audit(conn, bundle_id, "RE_AUDIT_BUNDLE" if re_audit_only else "PROCESS_BUNDLE", f"status={new_status}, findings={len(findings)}")
        conn.commit()
        return _assemble_bundle_response(conn, bundle_id)
    finally:
        conn.close()


@app.get("/api/bundles/{bundle_id}")
def get_bundle(bundle_id: str) -> Dict[str, Any]:
    conn = get_connection()
    try:
        return _assemble_bundle_response(conn, bundle_id)
    finally:
        conn.close()


@app.patch("/api/fields/{field_id}")
def update_field(field_id: str, payload: FieldUpdateRequest) -> Dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT ef.field_id, ef.name, d.bundle_id FROM ExtractedField ef JOIN Document d ON ef.doc_id = d.doc_id WHERE ef.field_id = ?",
            (field_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Field not found.")
        norm = normalise_field_value(row["name"], payload.value)
        conn.execute(
            "UPDATE ExtractedField SET raw_value = ?, normalised_value = ?, confidence = 1.0, edited_by_human = 1 WHERE field_id = ?",
            (payload.value.strip(), norm, field_id),
        )
        log_audit(conn, row["bundle_id"], "EDIT_FIELD", f"{row['name']} -> {norm}")
        conn.commit()
        return {"field_id": field_id, "name": row["name"], "normalised_value": norm}
    finally:
        conn.close()


@app.post("/api/findings/{finding_id}/review")
def review_finding(finding_id: str, payload: ReviewRequest) -> Dict[str, Any]:
    conn = get_connection()
    try:
        finding = conn.execute("SELECT * FROM Finding WHERE finding_id = ?", (finding_id,)).fetchone()
        if not finding:
            raise HTTPException(status_code=404, detail="Finding not found.")
        rev_id = f"REV-{uuid.uuid4().hex[:8].upper()}"
        conn.execute(
            "INSERT INTO Review (review_id, finding_id, decision, remark, reviewer) VALUES (?, ?, ?, ?, ?)",
            (rev_id, finding_id, payload.decision, payload.remark.strip(), payload.reviewer.strip()),
        )
        log_audit(conn, finding["bundle_id"], f"REVIEW_{payload.decision}", f"{finding['rule_id']}: {payload.remark}")
        conn.commit()
        return {"review_id": rev_id, "finding_id": finding_id, "decision": payload.decision}
    finally:
        conn.close()


@app.get("/api/bundles/{bundle_id}/report")
def export_report(bundle_id: str) -> FileResponse:
    conn = get_connection()
    try:
        data = _assemble_bundle_response(conn, bundle_id)
        out_path = str(DATA_DIR / "reports" / f"{bundle_id}_compliance_report.pdf")
        generate_compliance_pdf(out_path, data, data["documents"], data["matrix"], data["findings"])
        report_sha = hashlib.sha256(Path(out_path).read_bytes()).hexdigest()
        report_id = f"RPT-{uuid.uuid4().hex[:8].upper()}"
        conn.execute(
            "INSERT INTO Report (report_id, bundle_id, file_path, sha256) VALUES (?, ?, ?, ?)",
            (report_id, bundle_id, out_path, report_sha),
        )
        log_audit(conn, bundle_id, "EXPORT_REPORT", f"{report_id} ({report_sha[:12]}...)")
        conn.commit()
    finally:
        conn.close()
    return FileResponse(out_path, media_type="application/pdf", filename=f"{bundle_id}_Compliance_Certificate.pdf")
