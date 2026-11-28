import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse

from backend.database import init_db, get_connection, log_event
from backend.schemas import LCTermsInput
from backend.services.extractor import convert_to_image, extract_bundle_batch, warmup_vlm
from backend.services.rule_engine import run_cross_document_audit
from backend.services.report_generator import generate_audit_pdf

app = FastAPI(title="Autonomous Trade Finance Document Audit & Discrepancy Engine", version="1.0.0")
BUNDLES_DIR = Path("storage/bundles")


@app.on_event("startup")
def startup_event():
    init_db()
    BUNDLES_DIR.mkdir(parents=True, exist_ok=True)
    warmup_vlm()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@app.post("/api/bundles", status_code=201)
async def upload_bundle(
    commercial_invoice: UploadFile = File(...),
    bill_of_lading: UploadFile = File(...),
    packing_list: UploadFile = File(...),
    certificate_of_origin: UploadFile = File(...),
    lc_number: Optional[str] = Form(None),
    latest_shipment_date: Optional[str] = Form(None),
    port_of_loading: Optional[str] = Form(None),
    country_of_origin: Optional[str] = Form(None),
    lc_amount: Optional[float] = Form(None),
    actor: str = Form("trade_staff"),
):
    bundle_id = f"BND-{uuid.uuid4().hex[:8].upper()}"
    b_folder = BUNDLES_DIR / bundle_id
    b_folder.mkdir(parents=True, exist_ok=True)

    lc_terms = LCTermsInput(
        lc_number=lc_number or None,
        latest_shipment_date=latest_shipment_date or None,
        port_of_loading=port_of_loading or None,
        country_of_origin=country_of_origin or None,
        lc_amount=lc_amount,
    )

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO Bundle (bundle_id, status, lc_terms_json, created_at) VALUES (?, ?, ?, ?)",
            (bundle_id, "UPLOADED", lc_terms.model_dump_json(), datetime.utcnow().isoformat()),
        )

        uploads = {
            "commercial_invoice": commercial_invoice,
            "bill_of_lading": bill_of_lading,
            "packing_list": packing_list,
            "certificate_of_origin": certificate_of_origin,
        }

        for doc_type, up_file in uploads.items():
            raw_bytes = await up_file.read()
            file_hash = _sha256(raw_bytes)
            ext = Path(up_file.filename or "doc.png").suffix or ".png"
            saved_path = b_folder / f"{doc_type}{ext}"
            saved_path.write_bytes(raw_bytes)
            img_path = convert_to_image(saved_path)

            conn.execute(
                "INSERT INTO Document (doc_id, bundle_id, doc_type, file_path, sha256) VALUES (?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), bundle_id, doc_type, str(img_path), file_hash),
            )

        conn.commit()
    finally:
        conn.close()

    log_event(actor, "UPLOAD_BUNDLE", bundle_id)
    return {"bundle_id": bundle_id, "status": "UPLOADED"}


@app.post("/api/bundles/{bundle_id}/process")
def process_bundle(bundle_id: str, re_audit_only: bool = False, actor: str = "system"):
    conn = get_connection()
    try:
        b_row = conn.execute("SELECT * FROM Bundle WHERE bundle_id = ?", (bundle_id,)).fetchone()
        if not b_row:
            raise HTTPException(status_code=404, detail="Bundle not found")

        docs = conn.execute("SELECT * FROM Document WHERE bundle_id = ?", (bundle_id,)).fetchall()
        raw_docs = {}

        if not re_audit_only:
            batch_inputs = [(d["doc_type"], Path(d["file_path"])) for d in docs]
            batch_results = extract_bundle_batch(batch_inputs)
            for d in docs:
                conn.execute("DELETE FROM ExtractedField WHERE doc_id = ?", (d["doc_id"],))
                fields, conf = batch_results[d["doc_type"]]
                raw_docs[d["doc_type"]] = fields
                for k, v in fields.items():
                    conn.execute(
                        "INSERT INTO ExtractedField (field_id, doc_id, name, raw_value, normalised_value, confidence) VALUES (?, ?, ?, ?, ?, ?)",
                        (str(uuid.uuid4()), d["doc_id"], k, str(v), str(v).strip(), conf),
                    )
            conn.execute("UPDATE Bundle SET status = ? WHERE bundle_id = ?", ("EXTRACTED", bundle_id))
        else:
            for d in docs:
                f_rows = conn.execute("SELECT * FROM ExtractedField WHERE doc_id = ?", (d["doc_id"],)).fetchall()
                raw_docs[d["doc_type"]] = {r["name"]: r["normalised_value"] for r in f_rows}

        lc_terms = LCTermsInput(**json.loads(b_row["lc_terms_json"])) if b_row["lc_terms_json"] else None
        findings = run_cross_document_audit(raw_docs, lc_terms)

        conn.execute("DELETE FROM Finding WHERE bundle_id = ?", (bundle_id,))
        for f in findings:
            conn.execute(
                "INSERT INTO Finding (finding_id, bundle_id, rule_id, severity, source, field_name, values_json, explanation) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f["finding_id"],
                    bundle_id,
                    f["rule_id"],
                    f["severity"],
                    f["source"],
                    f["field_name"],
                    json.dumps(f["values"]),
                    f["explanation"],
                ),
            )

        new_status = "UNDER_REVIEW" if any(f["severity"] in ("CRITICAL", "WARNING") for f in findings) else "AUDITED"
        conn.execute("UPDATE Bundle SET status = ? WHERE bundle_id = ?", (new_status, bundle_id))
        conn.commit()
    finally:
        conn.close()

    log_event(actor, "PROCESS_BUNDLE", bundle_id)
    return {"bundle_id": bundle_id, "status": new_status, "findings_count": len(findings)}


@app.get("/api/bundles/{bundle_id}/findings")
def get_bundle_details(bundle_id: str):
    conn = get_connection()
    try:
        b_row = conn.execute("SELECT * FROM Bundle WHERE bundle_id = ?", (bundle_id,)).fetchone()
        if not b_row:
            raise HTTPException(status_code=404, detail="Bundle not found")

        docs_out = []
        for d in conn.execute("SELECT * FROM Document WHERE bundle_id = ?", (bundle_id,)).fetchall():
            fields = [
                dict(r)
                for r in conn.execute("SELECT * FROM ExtractedField WHERE doc_id = ?", (d["doc_id"],)).fetchall()
            ]
            docs_out.append({**dict(d), "fields": fields})

        findings_out = []
        for f in conn.execute("SELECT * FROM Finding WHERE bundle_id = ?", (bundle_id,)).fetchall():
            rev = conn.execute(
                "SELECT * FROM Review WHERE finding_id = ? ORDER BY reviewed_at DESC LIMIT 1", (f["finding_id"],)
            ).fetchone()
            findings_out.append(
                {
                    **dict(f),
                    "values": json.loads(f["values_json"]),
                    "decision": rev["decision"] if rev else "PENDING",
                    "remark": rev["remark"] if rev else "",
                }
            )
    finally:
        conn.close()

    return {
        "bundle": dict(b_row),
        "documents": docs_out,
        "findings": findings_out,
    }


@app.patch("/api/fields/{field_id}")
def update_extracted_field(field_id: str, new_value: str, actor: str = "auditor"):
    conn = get_connection()
    try:
        conn.execute("UPDATE ExtractedField SET normalised_value = ? WHERE field_id = ?", (new_value.strip(), field_id))
        conn.commit()
    finally:
        conn.close()
    log_event(actor, "EDIT_FIELD", field_id)
    return {"field_id": field_id, "normalised_value": new_value.strip()}


@app.post("/api/findings/{finding_id}/review")
def review_finding(finding_id: str, decision: str, remark: str = "", reviewer: str = "auditor"):
    if decision not in ("CONFIRMED", "DISMISSED"):
        raise HTTPException(status_code=400, detail="Decision must be CONFIRMED or DISMISSED")
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO Review (review_id, finding_id, decision, remark, reviewer, reviewed_at) VALUES (?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), finding_id, decision, remark, reviewer, datetime.utcnow().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()
    log_event(reviewer, f"REVIEW_{decision}", finding_id)
    return {"finding_id": finding_id, "decision": decision}


@app.get("/api/bundles/{bundle_id}/report")
def export_report(bundle_id: str, actor: str = "auditor"):
    details = get_bundle_details(bundle_id)
    lc_terms = json.loads(details["bundle"]["lc_terms_json"] or "{}")
    pdf_path = generate_audit_pdf(bundle_id, details["documents"], details["findings"], lc_terms)

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO Report (report_id, bundle_id, file_path, created_at) VALUES (?, ?, ?, ?)",
            (str(uuid.uuid4()), bundle_id, str(pdf_path), datetime.utcnow().isoformat()),
        )
        conn.execute("UPDATE Bundle SET status = ? WHERE bundle_id = ?", ("REPORT_EXPORTED", bundle_id))
        conn.commit()
    finally:
        conn.close()
    log_event(actor, "EXPORT_REPORT", bundle_id)
    return FileResponse(path=str(pdf_path), filename=pdf_path.name, media_type="application/pdf")