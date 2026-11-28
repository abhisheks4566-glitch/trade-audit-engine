from unittest.mock import patch
from backend.schemas import LCTermsInput
from backend.services.rule_engine import run_cross_document_audit


def _base_bundle():
    return {
        "commercial_invoice": {
            "invoice_no": "INV-1001",
            "invoice_date": "2026-11-10",
            "seller": "Apex Exports Pvt Ltd, India",
            "buyer": "Euro Imports GmbH, Germany",
            "hs_code": "6109.10.00",
            "description": "100% Cotton T-Shirts",
            "quantity": 500,
            "gross_weight": 1000.0,
            "total_amount": 10000.0,
            "currency": "USD",
        },
        "bill_of_lading": {
            "bl_no": "BL-2001",
            "shipper": "Apex Exports Pvt Ltd, India",
            "consignee": "Euro Imports GmbH, Germany",
            "port_of_loading": "Nhava Sheva, India",
            "port_of_discharge": "Hamburg, Germany",
            "shipped_date": "2026-11-14",
            "hs_code": "6109.10.00",
            "gross_weight": 1000.0,
            "container_no": "MSKU1234567",
        },
        "packing_list": {
            "packing_list_no": "PL-3001",
            "packages": 20,
            "net_weight": 920.0,
            "gross_weight": 1000.0,
            "hs_code": "6109.10.00",
            "description": "100% Cotton T-Shirts",
        },
        "certificate_of_origin": {
            "certificate_no": "COO-4001",
            "exporter": "Apex Exports Pvt Ltd, India",
            "country_of_origin": "India",
            "hs_code": "6109.10.00",
            "issue_date": "2026-11-14",
        },
    }


def _lc_terms():
    return LCTermsInput(
        lc_number="LC-999",
        latest_shipment_date="2026-11-16",
        port_of_loading="Nhava Sheva, India",
        country_of_origin="India",
        lc_amount=10200.0,
    )


@patch("backend.services.rule_engine._query_local_slm_r8", return_value={"match_score": 0.98, "is_consistent": True, "explanation": "Aligned."})
def test_clean_bundle_passes_all_rules(mock_slm):
    findings = run_cross_document_audit(_base_bundle(), _lc_terms())
    assert len(findings) == 0


@patch("backend.services.rule_engine._query_local_slm_r8", return_value={"match_score": 0.98, "is_consistent": True, "explanation": "Aligned."})
def test_rule_r1_hs_code_mismatch(mock_slm):
    docs = _base_bundle()
    docs["bill_of_lading"]["hs_code"] = "8471.30.01"
    findings = run_cross_document_audit(docs, _lc_terms())
    assert any(f["rule_id"] == "R1" and f["severity"] == "CRITICAL" for f in findings)


@patch("backend.services.rule_engine._query_local_slm_r8", return_value={"match_score": 0.98, "is_consistent": True, "explanation": "Aligned."})
def test_rule_r2_gross_weight_tolerance(mock_slm):
    docs = _base_bundle()
    docs["packing_list"]["gross_weight"] = 1150.0
    findings = run_cross_document_audit(docs, _lc_terms())
    assert any(f["rule_id"] == "R2" and f["severity"] == "CRITICAL" for f in findings)


@patch("backend.services.rule_engine._query_local_slm_r8", return_value={"match_score": 0.98, "is_consistent": True, "explanation": "Aligned."})
def test_rule_r4_late_shipment(mock_slm):
    docs = _base_bundle()
    docs["bill_of_lading"]["shipped_date"] = "2026-11-25"
    findings = run_cross_document_audit(docs, _lc_terms())
    assert any(f["rule_id"] == "R4" and f["severity"] == "CRITICAL" for f in findings)