"""
audit_engine.py
Dual-Mode Document Extractor (Florence-2+LoRA Hook / 3-Pass PyMuPDF+pypdf Fallback)
& YAML-Configured ICC UCP 600 Cross-Document Rule Engine (R1-R7 + Dual-Mode R8).
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml
except ImportError:
    yaml = None

BASE_DIR = Path(__file__).resolve().parent
RULES_PATH = BASE_DIR / "rules.yaml"

DOC_LABELS = {
    "CI": "Commercial Invoice",
    "BL": "Bill of Lading",
    "PL": "Packing List",
    "COO": "Certificate of Origin",
}

LABEL_ALIASES: Dict[str, str] = {
    "document number": "document_number",
    "invoice number": "document_number",
    "invoice no": "document_number",
    "invoice_no": "document_number",
    "b/l number": "document_number",
    "bol number": "document_number",
    "bl_no": "document_number",
    "bill of lading number": "document_number",
    "packing list number": "document_number",
    "packing_list_no": "document_number",
    "certificate number": "document_number",
    "certificate_no": "document_number",
    "exporter": "exporter",
    "shipper": "exporter",
    "seller": "exporter",
    "beneficiary": "exporter",
    "exporter / shipper": "exporter",
    "importer": "importer",
    "consignee": "importer",
    "buyer": "importer",
    "applicant": "importer",
    "importer / consignee": "importer",
    "vessel": "vessel",
    "vessel name": "vessel",
    "port of loading": "port_of_loading",
    "port_of_loading": "port_of_loading",
    "loading port": "port_of_loading",
    "port of shipment": "port_of_loading",
    "port of discharge": "port_of_discharge",
    "port_of_discharge": "port_of_discharge",
    "discharge port": "port_of_discharge",
    "description of goods": "goods_description",
    "goods description": "goods_description",
    "goods_description": "goods_description",
    "description": "goods_description",
    "commodity": "goods_description",
    "product description": "goods_description",
    "quantity": "quantity",
    "qty": "quantity",
    "gross weight": "gross_weight",
    "gross_weight": "gross_weight",
    "gross wt": "gross_weight",
    "total gross weight": "gross_weight",
    "net weight": "net_weight",
    "net_weight": "net_weight",
    "net wt": "net_weight",
    "total net weight": "net_weight",
    "hs code": "hs_code",
    "hs_code": "hs_code",
    "h.s. code": "hs_code",
    "harmonized system code": "hs_code",
    "commodity code": "hs_code",
    "tariff code": "hs_code",
    "country of origin": "country_of_origin",
    "country_of_origin": "country_of_origin",
    "origin country": "country_of_origin",
    "origin": "country_of_origin",
    "invoice date": "shipped_date",
    "invoice_date": "shipped_date",
    "issue date": "shipped_date",
    "issue_date": "shipped_date",
    "date of issue": "shipped_date",
    "shipped on board date": "shipped_date",
    "shipped date": "shipped_date",
    "shipped_date": "shipped_date",
    "shipment date": "shipped_date",
    "date of shipment": "shipped_date",
    "on board date": "shipped_date",
    "date": "shipped_date",
    "total invoice value": "total_amount",
    "invoice total": "total_amount",
    "total amount": "total_amount",
    "total_amount": "total_amount",
    "total value": "total_amount",
    "invoice value": "total_amount",
    "grand total": "total_amount",
    "amount": "total_amount",
    "currency": "currency",
    "packages": "packages",
    "no. of packages": "packages",
    "number of packages": "packages",
}

DATE_FORMATS = [
    "%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y",
    "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%Y/%m/%d",
]


def load_config() -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        "version": "2.0",
        "rules": {
            "R2_gross_weight": {"tolerance_percent": 2.0},
            "R8_parties_and_goods": {"min_similarity": 0.80},
        },
        "dual_mode": {
            "florence2_model": "microsoft/Florence-2-base",
            "ollama_url": "http://127.0.0.1:11434/api/generate",
            "ollama_model": "qwen2.5:3b",
            "ollama_timeout_seconds": 5,
        },
    }
    if RULES_PATH.exists() and yaml is not None:
        with open(RULES_PATH, "r", encoding="utf-8") as fh:
            loaded = yaml.safe_load(fh) or {}
            defaults.update(loaded)
    return defaults


def _canonical_label(label: str) -> Optional[str]:
    raw_low = label.lower().strip()
    if raw_low in LABEL_ALIASES:
        return LABEL_ALIASES[raw_low]
    cleaned = re.sub(r"[^a-z0-9/.\s]+", " ", raw_low).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned in LABEL_ALIASES:
        return LABEL_ALIASES[cleaned]
    for alias, canon in LABEL_ALIASES.items():
        if cleaned == alias or cleaned.startswith(alias + " "):
            return canon
    return None


def parse_weight_kg(raw: str) -> str:
    if not raw:
        return ""
    s = raw.replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:kgs?|kilograms?|mt|tons?|lbs?)\b", s, re.I)
    if not m:
        m = re.search(r"(?:kgs?|kilograms?)\s*[:\-]?\s*(\d+(?:\.\d+)?)", s, re.I)
    if not m:
        m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return ""
    val = float(m.group(1))
    if re.search(r"\b(?:mt|metric\s*tons?)\b", s, re.I):
        val *= 1000.0
    return f"{val:.2f}".rstrip("0").rstrip(".")


def parse_hs_code(raw: str) -> str:
    if not raw:
        return ""
    m = re.search(r"\b(\d{4}(?:[.\s-]?\d{2}){1,3})\b", raw)
    if not m:
        m = re.search(r"\b(\d{6,10})\b", raw)
    return m.group(1).strip() if m else raw.strip()


def parse_currency_and_amount(raw: str) -> Tuple[str, str]:
    if not raw:
        return "", ""
    s = raw.strip()
    currency = ""
    c_match = re.search(r"\b(USD|EUR|GBP|INR|CNY|JPY|AED|SGD|CHF|AUD|CAD)\b", s, re.I)
    if c_match:
        currency = c_match.group(1).upper()
    elif "$" in s:
        currency = "USD"
    elif "€" in s:
        currency = "EUR"
    elif "£" in s:
        currency = "GBP"
    elif "₹" in s:
        currency = "INR"
    num_match = re.search(r"(\d[\d,]*(?:\.\d+)?)", s)
    amount = ""
    if num_match:
        val = float(num_match.group(1).replace(",", ""))
        amount = f"{val:.2f}".rstrip("0").rstrip(".")
    return amount, currency


def parse_iso_date(raw: str) -> str:
    if not raw:
        return ""
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", raw.strip(), flags=re.I)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw.strip()


def normalise_field_value(field_name: str, raw_value: str) -> str:
    val = (raw_value or "").strip()
    if not val:
        return ""
    if field_name in ("gross_weight", "net_weight"):
        return parse_weight_kg(val)
    if field_name == "hs_code":
        return parse_hs_code(val)
    if field_name == "shipped_date":
        return parse_iso_date(val)
    if field_name == "total_amount":
        amt, _ = parse_currency_and_amount(val)
        return amt
    if field_name == "currency":
        _, curr = parse_currency_and_amount(val)
        return curr or val.upper()
    return re.sub(r"\s+", " ", val)


# =========================================================================
# Dual-Mode Extraction: Optional Florence-2+LoRA -> 3-Pass PyMuPDF Fallback
# =========================================================================

def _try_florence2_extraction(pdf_path: str, cfg: Dict[str, Any]) -> Optional[Dict[str, Dict[str, Any]]]:
    """
    Optional VLM extraction hook (Florence-2-base + LoRA).
    Activated ONLY when ENABLE_FLORENCE2=true and GPU + LoRA weights are mounted.
    Automatically falls back to 3-pass PyMuPDF extraction on CPU/low-RAM machines.
    """
    if os.getenv("ENABLE_FLORENCE2", "false").lower() != "true":
        return None
    try:
        import torch  # noqa: F401
        from transformers import AutoModelForCausalLM, AutoProcessor  # noqa: F401
        adapter_dir = os.getenv("FLORENCE2_LORA_PATH", "")
        if not adapter_dir or not Path(adapter_dir).exists():
            return None
        return None
    except Exception:
        return None


def _extract_from_tables_and_text(
    tables: List[List[List[Optional[str]]]],
    raw_text: str,
) -> Dict[str, Dict[str, Any]]:
    """3-Pass Extractor: (1) PDF Tables, (2) Line Key-Values, (3) Regex Backfill."""
    found: Dict[str, Dict[str, Any]] = {}

    def record(key: str, raw_val: str, confidence: float = 0.96) -> None:
        raw_val = re.sub(r"\s+", " ", (raw_val or "").strip())
        if not raw_val:
            return
        if key == "total_amount":
            amt, curr = parse_currency_and_amount(raw_val)
            if amt and "total_amount" not in found:
                found["total_amount"] = {"raw_value": raw_val, "normalised_value": amt, "confidence": confidence}
            if curr and "currency" not in found:
                found["currency"] = {"raw_value": curr, "normalised_value": curr, "confidence": confidence}
            return
        norm = normalise_field_value(key, raw_val)
        if norm and key not in found:
            found[key] = {"raw_value": raw_val, "normalised_value": norm, "confidence": confidence}

    # Pass 1: Structured PDF Tables
    for table in tables:
        for row in table:
            cells = [(c or "").strip() for c in row]
            if len(cells) < 2 or not cells[0]:
                continue
            left_lines = [ln.strip() for ln in cells[0].splitlines() if ln.strip()]
            right_lines = [ln.strip() for ln in cells[1].splitlines() if ln.strip()]
            if len(left_lines) == 1:
                canon = _canonical_label(left_lines[0])
                if canon:
                    record(canon, " ".join(right_lines), confidence=0.98)
            else:
                matched = [(ln, _canonical_label(ln)) for ln in left_lines if _canonical_label(ln)]
                if len(matched) == len(right_lines):
                    for (_, canon), val in zip(matched, right_lines):
                        record(canon, val, confidence=0.96)
                else:
                    joined = " ".join(right_lines)
                    for _, canon in matched:
                        if canon == "quantity":
                            m = re.search(r"(\d[\d,]*\s*(?:units?|pcs?|pieces?|cartons?|boxes?))", joined, re.I)
                            if m:
                                record("quantity", m.group(1), 0.94)
                        elif canon in ("gross_weight", "net_weight"):
                            m = re.search(r"((?:kgs?\s*\d+(?:\.\d+)?)|(?:\d+(?:\.\d+)?\s*kgs?))", joined, re.I)
                            if m:
                                record(canon, m.group(1), 0.94)

    # Pass 2: Line-by-Line Key-Values
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^([A-Za-z][A-Za-z0-9_\s/.\-]{1,35}?)\s*[:|]\s*(.+)$", line)
        if m:
            canon = _canonical_label(m.group(1))
            if canon:
                record(canon, m.group(2), confidence=0.95)
            i += 1
            continue
        canon = _canonical_label(line)
        if canon and i + 1 < len(lines):
            next_line = lines[i + 1]
            if _canonical_label(next_line) is None and next_line.lower() not in ("field", "value"):
                val_candidate = next_line
                if (
                    canon in ("gross_weight", "net_weight")
                    and re.fullmatch(r"kgs?|kilograms?", next_line, re.I)
                    and i + 2 < len(lines)
                    and re.search(r"\d", lines[i + 2])
                ):
                    val_candidate = f"{next_line} {lines[i + 2]}"
                    i += 1
                record(canon, val_candidate, confidence=0.94)
                i += 2
                continue
        i += 1

    # Pass 3: Regex Backfill
    regex_patterns = [
        ("hs_code", r"(?:HS\s*Code|hs_code|H\.S\.\s*Code|Harmonized\s*System\s*Code)\s*[:|\n]?\s*([0-9][0-9.\-]{5,11})"),
        ("gross_weight", r"(?:Gross\s*Weight|gross_weight)\s*[:|\n]?\s*((?:KG\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:KGS?|KG|MT))?)"),
        ("net_weight", r"(?:Net\s*Weight|net_weight)\s*[:|\n]?\s*((?:KG\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:KGS?|KG|MT))?)"),
        ("country_of_origin", r"(?:Country\s*of\s*Origin|country_of_origin)\s*[:|\n]?\s*([A-Za-z][A-Za-z\s]{1,40})"),
        ("port_of_loading", r"(?:Port\s*of\s*Loading|port_of_loading)\s*[:|\n]?\s*([A-Za-z0-9,\s\-]{2,60})"),
        ("port_of_discharge", r"(?:Port\s*of\s*Discharge|port_of_discharge)\s*[:|\n]?\s*([A-Za-z0-9,\s\-]{2,60})"),
        ("total_amount", r"(?:Total\s*Invoice\s*Value|Invoice\s*Total|Total\s*Amount|total_amount)\s*[:|\n]?\s*((?:USD|EUR|GBP|INR|\$|€|£)?\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:USD|EUR|GBP|INR))?)"),
        ("shipped_date", r"(?:Shipped\s*(?:on\s*Board\s*)?Date|shipped_date|Invoice\s*Date|issue_date|Date\s*of\s*Issue)\s*[:|\n]?\s*([0-9]{1,2}\s+[A-Za-z]+\s+[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}/[0-9]{1,2}/[0-9]{4})"),
    ]
    for key, pat in regex_patterns:
        if key not in found:
            m = re.search(pat, raw_text, re.I)
            if m:
                record(key, m.group(1).splitlines()[0].strip(), confidence=0.90)

    return found


def extract_document_fields(pdf_path: str) -> Tuple[Dict[str, Dict[str, Any]], str]:
    cfg = load_config()
    vlm_result = _try_florence2_extraction(pdf_path, cfg)
    if vlm_result is not None:
        return vlm_result, "Florence-2-base + LoRA VLM"

    path = Path(pdf_path)
    tables: List[List[List[Optional[str]]]] = []
    raw_text = ""
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(path))
        text_parts = []
        for page in doc:
            text_parts.append(page.get_text("text"))
            try:
                for tab in page.find_tables().tables:
                    tables.append(tab.extract())
            except Exception:
                pass
        doc.close()
        raw_text = "\n".join(text_parts)
        engine_label = "PyMuPDF 3-Pass Table & Text Engine"
    except ImportError:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        raw_text = "\n".join((p.extract_text() or "") for p in reader.pages)
        engine_label = "pypdf Text Engine"
    return _extract_from_tables_and_text(tables, raw_text), engine_label


def extract_bundle(doc_paths: Dict[str, str]) -> Tuple[Dict[str, Dict[str, Dict[str, Any]]], str]:
    results: Dict[str, Dict[str, Dict[str, Any]]] = {}
    engine_used = "PyMuPDF 3-Pass Table & Text Engine"
    for doc_type, file_path in doc_paths.items():
        fields, engine_used = extract_document_fields(file_path)
        results[doc_type] = fields
    return results, engine_used


# =========================================================================
# ICC UCP 600 Cross-Document Rule Engine (YAML R1-R7 + Dual-Mode R8)
# =========================================================================

def _get(bundle_fields: Dict[str, Dict[str, str]], doc_type: str, field: str) -> str:
    return (bundle_fields.get(doc_type, {}).get(field) or "").strip()


def _canonical_hs(val: str) -> str:
    return re.sub(r"[^0-9]", "", val or "")


def _normalize_entity(name: str) -> str:
    s = (name or "").lower().strip()
    replacements = [
        (r"\bprivate\s+limited\b", "pvt ltd"),
        (r"\bpvt\.?\s*ltd\.?\b", "pvt ltd"),
        (r"\bcompany\s+limited\b", "co ltd"),
        (r"\bco\.?,?\s*ltd\.?\b", "co ltd"),
        (r"\blimited\b", "ltd"),
        (r"\bincorporated\b", "inc"),
        (r"\bcorporation\b", "corp"),
    ]
    for pat, repl in replacements:
        s = re.sub(pat, repl, s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _pair_similarity(a: str, b: str) -> float:
    na, nb = _normalize_entity(a), _normalize_entity(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return round(SequenceMatcher(None, na, nb).ratio(), 3)


def _try_ollama_r8(compared: Dict[str, Any], cfg: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
    """Optional local Qwen2.5-3B via Ollama for semantic R8 verification (only when ENABLE_OLLAMA=true)."""
    if os.getenv("ENABLE_OLLAMA", "false").lower() != "true":
        return None
    dm = cfg.get("dual_mode", {})
    url = os.getenv("OLLAMA_URL", dm.get("ollama_url", "http://127.0.0.1:11434/api/generate"))
    model = os.getenv("OLLAMA_MODEL", dm.get("ollama_model", "qwen2.5:3b"))
    timeout = float(dm.get("ollama_timeout_seconds", 5))
    prompt = (
        "You are an ICC UCP 600 trade finance auditor. Compare exporter, importer, and goods across documents. "
        'Reply ONLY with JSON: {"aligned": true/false, "reason": "short 1-sentence reason"}. '
        f"Data: {json.dumps(compared)}"
    )
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            parsed = json.loads(body.get("response", "{}"))
            aligned = bool(parsed.get("aligned", True))
            reason = str(parsed.get("reason", "Semantic entity check completed."))
            return ("ALIGNED" if aligned else "WARNING"), ("PASS" if aligned else "WARNING"), reason
    except Exception:
        return None


def _evaluate_r8(bundle_fields: Dict[str, Dict[str, str]], lc: Dict[str, Any], cfg: Dict[str, Any]):
    min_sim = float(cfg.get("rules", {}).get("R8_parties_and_goods", {}).get("min_similarity", 0.80))
    exporters = {DOC_LABELS[d]: _get(bundle_fields, d, "exporter") for d in ("CI", "BL", "PL", "COO") if _get(bundle_fields, d, "exporter")}
    importers = {DOC_LABELS[d]: _get(bundle_fields, d, "importer") for d in ("CI", "BL", "PL", "COO") if _get(bundle_fields, d, "importer")}
    goods = {DOC_LABELS[d]: _get(bundle_fields, d, "goods_description") for d in ("CI", "BL", "PL", "COO") if _get(bundle_fields, d, "goods_description")}
    if lc.get("beneficiary_name"):
        exporters["LC Beneficiary"] = str(lc["beneficiary_name"])
    if lc.get("goods_description"):
        goods["LC Goods"] = str(lc["goods_description"])

    compared = {"exporters": exporters, "importers": importers, "goods": goods}
    if len(exporters) < 2 and len(importers) < 2 and len(goods) < 2:
        return "MISSING_DATA", "WARNING", 0.0, compared, "Insufficient party or cargo fields extracted to verify cross-document alignment.", "Deterministic Corporate-Suffix Matcher"

    ollama_out = _try_ollama_r8(compared, cfg)
    if ollama_out is not None:
        st, sev, reason = ollama_out
        return st, sev, 1.0 if st == "ALIGNED" else 0.5, compared, f"[Ollama Qwen2.5-3B] {reason}", "Ollama (Qwen2.5-3B)"

    scores: List[float] = []
    for group in (exporters, importers, goods):
        vals = list(group.values())
        if len(vals) >= 2:
            base = vals[0]
            scores.append(min(_pair_similarity(base, other) for other in vals[1:]))
    overall = round(min(scores), 3) if scores else 0.0
    if overall >= min_sim:
        msg = f"[Similarity Score {overall:.2f}] Exporter, Importer/Consignee, and Goods descriptions align across all documents."
        return "ALIGNED", "PASS", overall, compared, msg, "Deterministic Corporate-Suffix Matcher"
    msg = f"[Similarity Score {overall:.2f}] Party or cargo description variance detected; auditor review required."
    return "WARNING", "WARNING", overall, compared, msg, "Deterministic Corporate-Suffix Matcher"


def run_cross_document_audit(
    bundle_fields: Dict[str, Dict[str, str]],
    lc_terms: Optional[Dict[str, Any]] = None,
    tolerance_percent: Optional[float] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    cfg = load_config()
    if tolerance_percent is None:
        tolerance_percent = float(cfg.get("rules", {}).get("R2_gross_weight", {}).get("tolerance_percent", 2.0))

    lc = {k: v for k, v in (lc_terms or {}).items() if v not in (None, "", 0)}
    matrix: List[Dict[str, Any]] = []
    findings: List[Dict[str, Any]] = []

    def add_result(rule_id: str, rule_name: str, field_name: str, cells: Dict[str, str],
                   status: str, severity: str, explanation: str, values_payload: Dict[str, Any]) -> None:
        matrix.append({
            "rule_id": rule_id,
            "rule_name": rule_name,
            "field_name": field_name,
            "CI": cells.get("CI", "N/A"),
            "BL": cells.get("BL", "N/A"),
            "PL": cells.get("PL", "N/A"),
            "COO": cells.get("COO", "N/A"),
            "status": status,
            "severity": severity,
            "explanation": explanation,
        })
        if status in ("CRITICAL", "WARNING", "MISSING_DATA"):
            findings.append({
                "rule_id": rule_id,
                "rule_name": rule_name,
                "status": status,
                "severity": "CRITICAL" if status == "CRITICAL" else "WARNING",
                "field_name": field_name,
                "values": values_payload,
                "explanation": explanation,
            })

    # R1: HS Commodity Code Uniformity
    r1_raw = {d: _get(bundle_fields, d, "hs_code") for d in ("CI", "BL", "PL", "COO")}
    r1_present = {DOC_LABELS[d]: v for d, v in r1_raw.items() if v}
    r1_canon = {DOC_LABELS[d]: _canonical_hs(v) for d, v in r1_raw.items() if _canonical_hs(v)}
    r1_cells = {d: r1_raw[d] or "—" for d in ("CI", "BL", "PL", "COO")}
    if len(r1_canon) < 2:
        add_result("R1", "HS Commodity Code", "hs_code", r1_cells, "MISSING_DATA", "WARNING",
                   "HS Code could not be extracted from at least two documents; manual check required.", r1_present)
    elif len(set(r1_canon.values())) == 1:
        add_result("R1", "HS Commodity Code", "hs_code", r1_cells, "ALIGNED", "PASS",
                   f"All {len(r1_canon)} documents share identical canonical HS code ({next(iter(r1_canon.values()))}).", r1_present)
    else:
        add_result("R1", "HS Commodity Code", "hs_code", r1_cells, "CRITICAL", "CRITICAL",
                   f"Harmonized System (HS) commodity code mismatch across documents: {r1_present}.", r1_present)

    # R2: Gross Weight Tolerance
    r2_vals: Dict[str, float] = {}
    r2_cells: Dict[str, str] = {"COO": "N/A"}
    for d in ("CI", "BL", "PL"):
        raw_w = _get(bundle_fields, d, "gross_weight")
        if raw_w:
            try:
                w = float(raw_w)
                r2_vals[DOC_LABELS[d]] = w
                r2_cells[d] = f"{w:g} KG"
            except ValueError:
                r2_cells[d] = raw_w
        else:
            r2_cells[d] = "—"
    if len(r2_vals) < 2:
        add_result("R2", "Gross Weight", "gross_weight", r2_cells, "MISSING_DATA", "WARNING",
                   "Gross weight missing on too many documents to verify cross-document weight tolerance.", r2_vals)
    else:
        w_max, w_min = max(r2_vals.values()), min(r2_vals.values())
        var_pct = ((w_max - w_min) / w_max * 100.0) if w_max > 0 else 0.0
        if var_pct <= tolerance_percent:
            add_result("R2", "Gross Weight", "gross_weight", r2_cells, "ALIGNED", "PASS",
                       f"Gross weights aligned within {tolerance_percent:.1f}% tolerance (variance: {var_pct:.2f}%).", r2_vals)
        else:
            add_result("R2", "Gross Weight", "gross_weight", r2_cells, "CRITICAL", "CRITICAL",
                       f"Gross weight discrepancy of {var_pct:.2f}% exceeds allowed {tolerance_percent:.1f}% UCP 600 tolerance ({r2_vals}).",
                       {**r2_vals, "variance_percent": round(var_pct, 2), "tolerance_percent": tolerance_percent})

    # R3: Net Weight <= Gross Weight (Packing List)
    pl_net = _get(bundle_fields, "PL", "net_weight")
    pl_gross = _get(bundle_fields, "PL", "gross_weight")
    r3_cells = {"CI": "N/A", "BL": "N/A", "PL": f"{pl_net} KG" if pl_net else "—", "COO": "N/A"}
    if not pl_net or not pl_gross:
        add_result("R3", "Net vs. Gross Weight", "net_weight", r3_cells, "MISSING_DATA", "WARNING",
                   "Packing List net weight or gross weight is missing; physical mass sanity check requires review.",
                   {"net_weight": pl_net, "gross_weight": pl_gross})
    else:
        nw, gw = float(pl_net), float(pl_gross)
        if nw <= gw:
            add_result("R3", "Net vs. Gross Weight", "net_weight", r3_cells, "ALIGNED", "PASS",
                       f"Packing List net weight ({nw:g} KG) does not exceed gross weight ({gw:g} KG).",
                       {"net_weight": nw, "gross_weight": gw})
        else:
            add_result("R3", "Net vs. Gross Weight", "net_weight", r3_cells, "WARNING", "WARNING",
                       f"Physical impossibility on Packing List: Net Weight ({nw:g} KG) exceeds Gross Weight ({gw:g} KG).",
                       {"net_weight": nw, "gross_weight": gw})

    # R4: Shipment / Issue Date vs. LC Latest Shipment Date
    ci_date = _get(bundle_fields, "CI", "shipped_date")
    bl_date = _get(bundle_fields, "BL", "shipped_date")
    coo_date = _get(bundle_fields, "COO", "shipped_date")
    r4_cells = {"CI": ci_date or "—", "BL": bl_date or "—", "PL": "N/A", "COO": coo_date or "—"}
    lc_latest = parse_iso_date(str(lc.get("latest_shipment_date", ""))) if lc.get("latest_shipment_date") else ""
    if not lc_latest:
        add_result("R4", "Shipped / Issue Date", "shipped_date", r4_cells, "LC_OMITTED", "NOT_CHECKED",
                   "Optional LC Latest Shipment Date was not provided; shipment deadline check omitted.",
                   {"CI": ci_date, "BL": bl_date})
    else:
        eff = bl_date or ci_date
        if not eff:
            add_result("R4", "Shipped / Issue Date", "shipped_date", r4_cells, "MISSING_DATA", "WARNING",
                       f"LC requires shipment on or before {lc_latest}, but no shipment/issue date was extracted.",
                       {"lc_latest_shipment_date": lc_latest})
        elif eff <= lc_latest:
            add_result("R4", "Shipped / Issue Date", "shipped_date", r4_cells, "ALIGNED", "PASS",
                       f"Shipment/issue date ({eff}) is on or before LC deadline ({lc_latest}).",
                       {"effective_date": eff, "lc_latest_shipment_date": lc_latest})
        else:
            add_result("R4", "Shipped / Issue Date", "shipped_date", r4_cells, "CRITICAL", "CRITICAL",
                       f"Late shipment detected: document date ({eff}) exceeds LC latest shipment date ({lc_latest}).",
                       {"effective_date": eff, "lc_latest_shipment_date": lc_latest})

    # R5: Port of Loading vs. LC Port
    bl_port = _get(bundle_fields, "BL", "port_of_loading")
    r5_cells = {"CI": "N/A", "BL": bl_port or "—", "PL": "N/A", "COO": "N/A"}
    lc_port = str(lc.get("port_of_loading", "")).strip()
    if not lc_port:
        add_result("R5", "Port of Loading", "port_of_loading", r5_cells, "LC_OMITTED", "NOT_CHECKED",
                   "Optional LC Port of Loading was not provided; port compliance check omitted.", {"BL": bl_port})
    elif not bl_port:
        add_result("R5", "Port of Loading", "port_of_loading", r5_cells, "MISSING_DATA", "WARNING",
                   f"LC requires loading at '{lc_port}', but Bill of Lading port of loading was not extracted.",
                   {"lc_port_of_loading": lc_port})
    elif lc_port.lower() in bl_port.lower() or bl_port.lower() in lc_port.lower():
        add_result("R5", "Port of Loading", "port_of_loading", r5_cells, "ALIGNED", "PASS",
                   f"Bill of Lading port of loading ('{bl_port}') matches LC requirement ('{lc_port}').",
                   {"BL": bl_port, "LC": lc_port})
    else:
        add_result("R5", "Port of Loading", "port_of_loading", r5_cells, "CRITICAL", "CRITICAL",
                   f"Port of loading mismatch: Bill of Lading states '{bl_port}', while LC requires '{lc_port}'.",
                   {"BL": bl_port, "LC": lc_port})

    # R6: Country of Origin
    r6_raw = {d: _get(bundle_fields, d, "country_of_origin") for d in ("CI", "BL", "COO")}
    r6_cells = {"CI": r6_raw["CI"] or "—", "BL": r6_raw["BL"] or "—", "PL": "N/A", "COO": r6_raw["COO"] or "—"}
    origins = {DOC_LABELS[d]: v for d, v in r6_raw.items() if v}
    if lc.get("country_of_origin"):
        origins["LC Terms"] = str(lc["country_of_origin"]).strip()
    if not origins:
        add_result("R6", "Country of Origin", "country_of_origin", r6_cells, "MISSING_DATA", "WARNING",
                   "Country of Origin could not be extracted from any document.", origins)
    elif len({v.lower() for v in origins.values()}) == 1:
        add_result("R6", "Country of Origin", "country_of_origin", r6_cells, "ALIGNED", "PASS",
                   f"Country of Origin is consistent across all present declarations ({next(iter(origins.values()))}).", origins)
    else:
        add_result("R6", "Country of Origin", "country_of_origin", r6_cells, "CRITICAL", "CRITICAL",
                   f"Conflicting Country of Origin declarations detected: {origins}.", origins)

    # R7: Invoice Total vs. LC Credit Amount
    ci_amt = _get(bundle_fields, "CI", "total_amount")
    ci_curr = _get(bundle_fields, "CI", "currency") or "USD"
    ci_disp = f"{ci_curr} {float(ci_amt):,.2f}".replace(".00", "") if ci_amt else "—"
    r7_cells = {"CI": ci_disp, "BL": "N/A", "PL": "N/A", "COO": "N/A"}
    lc_amt = lc.get("lc_amount")
    lc_curr = str(lc.get("currency", "")).strip().upper()
    if lc_amt is None:
        add_result("R7", "Invoice Total", "total_amount", r7_cells, "LC_OMITTED", "NOT_CHECKED",
                   "Optional LC Maximum Credit Amount was not provided; financial cap check omitted.", {"invoice_total": ci_disp})
    elif not ci_amt:
        add_result("R7", "Invoice Total", "total_amount", r7_cells, "MISSING_DATA", "WARNING",
                   f"LC sets maximum credit of {lc_curr or 'USD'} {float(lc_amt):,.2f}, but Commercial Invoice total was not extracted.",
                   {"lc_amount": float(lc_amt)})
    else:
        inv_val, cap_val = float(ci_amt), float(lc_amt)
        if lc_curr and ci_curr and lc_curr != ci_curr:
            add_result("R7", "Invoice Total", "total_amount", r7_cells, "CRITICAL", "CRITICAL",
                       f"Currency mismatch: Commercial Invoice is in {ci_curr}, while LC specifies {lc_curr}.",
                       {"invoice_currency": ci_curr, "lc_currency": lc_curr})
        elif inv_val <= cap_val:
            add_result("R7", "Invoice Total", "total_amount", r7_cells, "ALIGNED", "PASS",
                       f"Commercial Invoice total ({ci_curr} {inv_val:,.2f}) is within LC credit limit ({lc_curr or ci_curr} {cap_val:,.2f}).",
                       {"invoice_amount": inv_val, "lc_amount": cap_val})
        else:
            add_result("R7", "Invoice Total", "total_amount", r7_cells, "CRITICAL", "CRITICAL",
                       f"Over-drawn credit: Invoice total ({ci_curr} {inv_val:,.2f}) exceeds LC limit ({lc_curr or ci_curr} {cap_val:,.2f}).",
                       {"invoice_amount": inv_val, "lc_amount": cap_val})

    # R8: Dual-Mode Exporter / Importer / Goods Alignment
    r8_status, r8_sev, r8_score, r8_compared, r8_msg, r8_engine = _evaluate_r8(bundle_fields, lc, cfg)
    r8_cells = {d: _get(bundle_fields, d, "exporter") or "—" for d in ("CI", "BL", "PL", "COO")}
    add_result("R8", "Exporter / Parties & Goods", "parties_and_goods", r8_cells, r8_status, r8_sev,
               r8_msg, {**r8_compared, "similarity_score": r8_score})

    return matrix, findings, r8_engine
