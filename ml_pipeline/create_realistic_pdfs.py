from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

OUT_DIR = Path.home() / "Desktop" / "Trade_Audit_Test_Bundles"


def _make_pdf(path: Path, title: str, subtitle: str, rows: list[list[str]], accent_hex: str = "#0F234B"):
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=A4, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>{title}</b>", styles["Title"]),
        Paragraph(subtitle, styles["Normal"]),
        Spacer(1, 16),
    ]
    tbl = Table([["Field", "Declared Value"]] + rows, colWidths=[180, 330])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(accent_hex)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("GRID", (0, 0), (-1, -1), 0.6, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.white]),
                ("PADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)


def build_all():
    # =========================================================================
    # BUNDLE 1: CLEAN EXPORT (All Rules R1-R8 Pass)
    # Optional LC Terms to test:
    #   Latest Shipment Date: 2026-11-20 | Port of Loading: Nhava Sheva, India
    #   Country of Origin: India         | LC Max Amount: 45000
    # =========================================================================
    b1 = OUT_DIR / "Bundle_1_Clean_Steel_Gears"
    _make_pdf(b1 / "1_Commercial_Invoice.pdf", "COMMERCIAL INVOICE", "Ref: INV-2026-8810 | LC: LC-DE-9041", [
        ["invoice_no", "INV-2026-8810"],
        ["invoice_date", "2026-11-12"],
        ["seller", "Bharat Forge & Gears Pvt Ltd, India"],
        ["buyer", "Rheinland Industrial GmbH, Germany"],
        ["hs_code", "8483.40.00"],
        ["description", "Precision Helical Steel Transmission Gears"],
        ["quantity", "500"],
        ["gross_weight", "2450.0"],
        ["total_amount", "42000.00"],
        ["currency", "USD"],
    ])
    _make_pdf(b1 / "2_Bill_of_Lading.pdf", "OCEAN BILL OF LADING", "Carrier: Maersk Line | Clean On Board", [
        ["bl_no", "MAEU7741209"],
        ["shipper", "Bharat Forge & Gears Private Limited, India"],
        ["consignee", "Rheinland Industrial GmbH, Germany"],
        ["port_of_loading", "Nhava Sheva, India"],
        ["port_of_discharge", "Hamburg, Germany"],
        ["shipped_date", "2026-11-15"],
        ["hs_code", "8483.40.00"],
        ["gross_weight", "2450.0"],
        ["container_no", "MSKU9012844"],
    ])
    _make_pdf(b1 / "3_Packing_List.pdf", "EXPORT PACKING LIST", "Ref: PL-2026-8810 | Wooden Crates", [
        ["packing_list_no", "PL-2026-8810"],
        ["packages", "20"],
        ["net_weight", "2300.0"],
        ["gross_weight", "2450.0"],
        ["hs_code", "8483.40.00"],
        ["description", "Precision Helical Steel Transmission Gears"],
    ])
    _make_pdf(b1 / "4_Certificate_of_Origin.pdf", "CERTIFICATE OF ORIGIN", "Chamber of Commerce • India", [
        ["certificate_no", "COO-IN-55102"],
        ["exporter", "Bharat Forge & Gears Pvt Ltd, India"],
        ["country_of_origin", "India"],
        ["hs_code", "8483.40.00"],
        ["issue_date", "2026-11-15"],
    ])

    # =========================================================================
    # BUNDLE 2: DISCREPANT (R1 HS Code Mismatch + R2 Gross Weight Variance)
    # =========================================================================
    b2 = OUT_DIR / "Bundle_2_HS_and_Weight_Mismatch"
    _make_pdf(b2 / "1_Commercial_Invoice.pdf", "COMMERCIAL INVOICE", "Ref: INV-2026-9921", [
        ["invoice_no", "INV-2026-9921"],
        ["invoice_date", "2026-11-14"],
        ["seller", "Deccan Agro Exports Ltd, India"],
        ["buyer", "Nordic Foods AB, Sweden"],
        ["hs_code", "1006.30.20"],
        ["description", "Aged Indian Basmati Rice (25kg Sacks)"],
        ["quantity", "1000"],
        ["gross_weight", "5000.0"],
        ["total_amount", "19500.00"],
        ["currency", "USD"],
    ], "#4A151B")
    _make_pdf(b2 / "2_Bill_of_Lading.pdf", "OCEAN BILL OF LADING", "Carrier: COSCO Shipping", [
        ["bl_no", "COSU8812041"],
        ["shipper", "Deccan Agro Exports Ltd, India"],
        ["consignee", "Nordic Foods AB, Sweden"],
        ["port_of_loading", "Mundra, India"],
        ["port_of_discharge", "Gothenburg, Sweden"],
        ["shipped_date", "2026-11-17"],
        ["hs_code", "8517.13.00"],  # R1 CRITICAL MISMATCH (Electronics HS code instead of Rice)
        ["gross_weight", "5000.0"],
        ["container_no", "CSNU5519201"],
    ], "#4A151B")
    _make_pdf(b2 / "3_Packing_List.pdf", "EXPORT PACKING LIST", "Ref: PL-2026-9921", [
        ["packing_list_no", "PL-2026-9921"],
        ["packages", "200"],
        ["net_weight", "4850.0"],
        ["gross_weight", "4250.0"],  # R2 CRITICAL MISMATCH (15% lower than 5000kg) + R3 Net > Gross
        ["hs_code", "1006.30.20"],
        ["description", "Aged Indian Basmati Rice (25kg Sacks)"],
    ], "#4A151B")
    _make_pdf(b2 / "4_Certificate_of_Origin.pdf", "CERTIFICATE OF ORIGIN", "Chamber of Commerce • India", [
        ["certificate_no", "COO-IN-66209"],
        ["exporter", "Deccan Agro Exports Ltd, India"],
        ["country_of_origin", "India"],
        ["hs_code", "1006.30.20"],
        ["issue_date", "2026-11-17"],
    ], "#4A151B")

    # =========================================================================
    # BUNDLE 3: LC STIPULATION VIOLATION (R4 Late Shipment + R7 Over-Invoicing)
    # Enter in Optional LC Terms:
    #   Latest Shipment Date: 2026-11-15 | Port of Loading: Chennai, India
    #   Country of Origin: India         | LC Max Amount: 25000
    # =========================================================================
    b3 = OUT_DIR / "Bundle_3_Late_Shipment_Over_LC"
    _make_pdf(b3 / "1_Commercial_Invoice.pdf", "COMMERCIAL INVOICE", "Ref: INV-2026-3304", [
        ["invoice_no", "INV-2026-3304"],
        ["invoice_date", "2026-11-18"],
        ["seller", "Kaveri Textiles Pvt Ltd, India"],
        ["buyer", "Thames Apparel Group Ltd, UK"],
        ["hs_code", "6109.10.00"],
        ["description", "Organic Combed Cotton T-Shirts"],
        ["quantity", "3000"],
        ["gross_weight", "1200.0"],
        ["total_amount", "29800.00"],  # R7 CRITICAL: Exceeds LC Max Amount 25000 + 5% tolerance
        ["currency", "USD"],
    ], "#1E293B")
    _make_pdf(b3 / "2_Bill_of_Lading.pdf", "OCEAN BILL OF LADING", "Carrier: MSC", [
        ["bl_no", "MSCU4409182"],
        ["shipper", "Kaveri Textiles Pvt Ltd, India"],
        ["consignee", "Thames Apparel Group Ltd, UK"],
        ["port_of_loading", "Chennai, India"],
        ["port_of_discharge", "Felixstowe, UK"],
        ["shipped_date", "2026-11-24"],  # R4 CRITICAL: Shipped after LC deadline 2026-11-15
        ["hs_code", "6109.10.00"],
        ["gross_weight", "1200.0"],
        ["container_no", "MSCU7710293"],
    ], "#1E293B")
    _make_pdf(b3 / "3_Packing_List.pdf", "EXPORT PACKING LIST", "Ref: PL-2026-3304", [
        ["packing_list_no", "PL-2026-3304"],
        ["packages", "60"],
        ["net_weight", "1120.0"],
        ["gross_weight", "1200.0"],
        ["hs_code", "6109.10.00"],
        ["description", "Organic Combed Cotton T-Shirts"],
    ], "#1E293B")
    _make_pdf(b3 / "4_Certificate_of_Origin.pdf", "CERTIFICATE OF ORIGIN", "Chamber of Commerce • India", [
        ["certificate_no", "COO-IN-99104"],
        ["exporter", "Kaveri Textiles Pvt Ltd, India"],
        ["country_of_origin", "India"],
        ["hs_code", "6109.10.00"],
        ["issue_date", "2026-11-24"],
    ], "#1E293B")

    print(f"SUCCESS! 3 PDF Bundles generated at: {OUT_DIR}")


if __name__ == "__main__":
    build_all()