from datetime import datetime
from pathlib import Path
from typing import List, Dict
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

REPORTS_DIR = Path("storage/reports")


def generate_audit_pdf(
    bundle_id: str,
    documents: List[Dict],
    findings: List[Dict],
    lc_terms: Dict,
) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / f"LC_Preliminary_Audit_{bundle_id}.pdf"

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("TitleCustom", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor("#0F234B"))
    sub_style = ParagraphStyle("SubCustom", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#555555"))
    warn_style = ParagraphStyle(
        "WarnBox",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#7A1C1C"),
        backColor=colors.HexColor("#FDF2F2"),
        borderPadding=8,
    )

    elements = []
    elements.append(Paragraph("PRELIMINARY LETTER OF CREDIT (LC) COMPLIANCE AUDIT REPORT", title_style))
    elements.append(Paragraph(f"Bundle ID: <b>{bundle_id}</b> | Generated (UTC): {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} | Processing Mode: 100% Local Air-Gapped Host", sub_style))
    elements.append(Spacer(1, 12))

    elements.append(
        Paragraph(
            "<b>REGULATORY & ETHICAL NOTICE:</b> Findings in this report are automated preliminary review indicators "
            "only. They do not establish fraud, Trade-Based Money Laundering (TBML), or ICC UCP 600 non-compliance, "
            "and do not replace final sign-off by an authorized trade-finance officer.",
            warn_style,
        )
    )
    elements.append(Spacer(1, 14))

    elements.append(Paragraph("1. Audited Document Bundle & Cryptographic Provenance", styles["Heading3"]))
    doc_rows = [["Document Type", "File Name", "SHA-256 Integrity Hash"]]
    for d in documents:
        doc_rows.append([
            d["doc_type"].replace("_", " ").title(),
            Path(d["file_path"]).name,
            d["sha256"][:32] + "...",
        ])
    t_docs = Table(doc_rows, colWidths=[140, 170, 210])
    t_docs.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F234B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(t_docs)
    elements.append(Spacer(1, 14))

    elements.append(Paragraph("2. Cross-Document Consistency Findings (Rules R1–R8)", styles["Heading3"]))
    if not findings:
        elements.append(Paragraph("No discrepancies detected across rules R1–R8.", styles["Normal"]))
    else:
        f_rows = [["Rule", "Severity", "Engine", "Auditor Status", "Audit Explanation"]]
        for f in findings:
            f_rows.append([
                f["rule_id"],
                f["severity"],
                f["source"],
                f.get("decision", "PENDING"),
                Paragraph(f["explanation"], styles["Normal"]),
            ])
        t_find = Table(f_rows, colWidths=[45, 75, 50, 80, 270])
        t_find.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A6E")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(t_find)

    doc.build(elements)
    return out_path