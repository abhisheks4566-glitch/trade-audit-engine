"""Automated unit tests for Trade Finance Document Audit Engine."""
from audit_engine import load_config, run_cross_document_audit


def test_yaml_config_loads():
    cfg = load_config()
    assert cfg["rules"]["R2_gross_weight"]["tolerance_percent"] == 2.0


def test_clean_bundle_all_aligned():
    fields = {
        "CI": {"hs_code": "85171300", "gross_weight": "1000", "country_of_origin": "China", "total_amount": "50000", "currency": "USD", "shipped_date": "2026-11-12", "exporter": "Shenzhen Demo Electronics Co., Ltd.", "importer": "Meerut Demo Imports Pvt. Ltd.", "goods_description": "Mobile Phone"},
        "BL": {"hs_code": "8517.13.00", "gross_weight": "1000", "country_of_origin": "China", "port_of_loading": "Shenzhen, China", "exporter": "Shenzhen Demo Electronics Company Limited", "importer": "Meerut Demo Imports Private Limited", "goods_description": "Mobile Phone"},
        "PL": {"hs_code": "85171300", "gross_weight": "1010", "net_weight": "950", "exporter": "Shenzhen Demo Electronics Co., Ltd.", "importer": "Meerut Demo Imports Pvt. Ltd.", "goods_description": "Mobile Phone"},
        "COO": {"hs_code": "85171300", "country_of_origin": "China", "exporter": "Shenzhen Demo Electronics Co., Ltd.", "importer": "Meerut Demo Imports Pvt. Ltd.", "goods_description": "Mobile Phone"},
    }
    lc = {"latest_shipment_date": "2026-11-15", "port_of_loading": "Shenzhen, China", "country_of_origin": "China", "lc_amount": 55000, "currency": "USD"}
    matrix, findings, _ = run_cross_document_audit(fields, lc)
    assert len(findings) == 0
    assert all(row["status"] == "ALIGNED" for row in matrix)


def test_gross_weight_breach_detected():
    fields = {
        "CI": {"hs_code": "85171300", "gross_weight": "1000", "country_of_origin": "China", "exporter": "A", "importer": "B", "goods_description": "Phone"},
        "BL": {"hs_code": "85171300", "gross_weight": "1000", "country_of_origin": "China", "exporter": "A", "importer": "B", "goods_description": "Phone"},
        "PL": {"hs_code": "85171300", "gross_weight": "1200", "net_weight": "950", "exporter": "A", "importer": "B", "goods_description": "Phone"},
        "COO": {"hs_code": "85171300", "country_of_origin": "China", "exporter": "A", "importer": "B", "goods_description": "Phone"},
    }
    _, findings, _ = run_cross_document_audit(fields, {})
    assert {f["rule_id"]: f["status"] for f in findings} == {"R2": "CRITICAL"}


def test_empty_fields_flagged_missing_data():
    matrix, findings, _ = run_cross_document_audit({"CI": {}, "BL": {}, "PL": {}, "COO": {}}, {})
    by_id = {r["rule_id"]: r["status"] for r in matrix}
    assert by_id["R1"] == "MISSING_DATA"
    assert by_id["R2"] == "MISSING_DATA"
    assert not any(f["status"] == "CRITICAL" for f in findings)
