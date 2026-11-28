import gc
import json
import re
import time
from pathlib import Path
from typing import Dict, Any, Tuple, List
import fitz  # PyMuPDF
import torch
from PIL import Image
from transformers import AutoProcessor, AutoModelForCausalLM, PretrainedConfig
from peft import PeftModel

if not hasattr(PretrainedConfig, "forced_bos_token_id"):
    PretrainedConfig.forced_bos_token_id = None

BASE_MODEL_ID = "microsoft/Florence-2-base"
LORA_DIR = Path("ml_pipeline/florence2_trade_lora")
TASK_PROMPT = "<DOC_EXTRACT>"

_processor = None
_model = None
_vlm_unavailable = False
_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
_dtype = torch.float16 if _device.type == "cuda" else torch.float32


def convert_to_image(file_path: Path) -> Path:
    """Renders page 1 of a PDF at 130 DPI to PNG while keeping the original PDF for fallback."""
    if file_path.suffix.lower() == ".pdf":
        doc = fitz.open(file_path)
        page = doc.load_page(0)
        pix = page.get_pixmap(dpi=130)
        out_png = file_path.with_suffix(".png")
        pix.save(str(out_png))
        doc.close()
        return out_png
    return file_path


def _load_vlm():
    """Loads Florence-2-base + LoRA adapter lazily with low_cpu_mem_usage."""
    global _processor, _model, _vlm_unavailable
    if _model is not None:
        return _processor, _model
    if _vlm_unavailable:
        return None, None

    try:
        print(f"[Extractor] Loading Florence-2 VLM on {_device} ({_dtype})...")
        source = str(LORA_DIR) if LORA_DIR.exists() else BASE_MODEL_ID
        _processor = AutoProcessor.from_pretrained(source, trust_remote_code=True)
        base = AutoModelForCausalLM.from_pretrained(
            BASE_MODEL_ID,
            torch_dtype=_dtype,
            low_cpu_mem_usage=True,
            attn_implementation="eager",
            trust_remote_code=True,
        ).to(_device)

        if LORA_DIR.exists():
            _model = PeftModel.from_pretrained(base, str(LORA_DIR)).to(_device)
        else:
            _model = base

        _model.eval()
        gc.collect()
        print("[Extractor] Florence-2 VLM ready.")
        return _processor, _model
    except Exception as e:
        print(f"[Extractor] VLM load skipped/unavailable ({e}); switching to structured PDF parser fallback.")
        _vlm_unavailable = True
        return None, None


def warmup_vlm():
    _load_vlm()


def _normalize_key(raw_k: str) -> str:
    k = re.sub(r"[^a-z0-9_]", "_", raw_k.strip().lower())
    k = re.sub(r"_+", "_", k).strip("_")
    aliases = {
        "invoicedate": "invoice_date",
        "invoiceno": "invoice_no",
        "packinglistno": "packing_list_no",
        "hscode": "hs_code",
        "grossweight": "gross_weight",
        "grosswt": "gross_weight",
        "netweight": "net_weight",
        "netwt": "net_weight",
        "totalamount": "total_amount",
        "portofloading": "port_of_loading",
        "portofdischarge": "port_of_discharge",
        "shippeddate": "shipped_date",
        "containerno": "container_no",
        "certificateno": "certificate_no",
        "countryoforigin": "country_of_origin",
        "issuedate": "issue_date",
    }
    return aliases.get(k.replace("_", ""), k)


def _clean_val(norm_k: str, val: str) -> str:
    v = str(val).strip()
    if norm_k in ("invoice_date", "shipped_date", "issue_date"):
        v = re.sub(r"\s*-\s*", "-", v)
    return v


def _extract_from_pdf_text(img_path: Path) -> Tuple[Dict[str, Any], float]:
    """Fallback structured extractor when running on low-RAM cloud hosts without VLM headroom."""
    pdf_path = img_path.with_suffix(".pdf")
    if not pdf_path.exists():
        return {}, 0.50

    doc = fitz.open(pdf_path)
    lines = [ln.strip() for ln in doc.load_page(0).get_text("text").splitlines() if ln.strip()]
    doc.close()

    known_keys = {
        "invoice_no", "invoice date", "invoice_date", "seller", "buyer", "hs_code",
        "description", "quantity", "gross_weight", "net_weight", "total_amount",
        "currency", "bl_no", "shipper", "consignee", "port_of_loading",
        "port_of_discharge", "shipped_date", "container_no", "packing_list_no",
        "packages", "certificate_no", "exporter", "country_of_origin", "issue_date",
    }

    extracted = {}
    for i, line in enumerate(lines):
        low = line.lower()
        if low in known_keys and i + 1 < len(lines):
            nk = _normalize_key(low)
            extracted[nk] = _clean_val(nk, lines[i + 1])
        elif ":" in line:
            k, v = line.split(":", 1)
            if k.strip().lower() in known_keys and v.strip():
                nk = _normalize_key(k)
                extracted[nk] = _clean_val(nk, v)

    return extracted, (0.91 if extracted else 0.50)


def _parse_output(decoded: str) -> Tuple[Dict[str, Any], float]:
    cleaned = re.sub(r'"fields"\s*:\s*\{\s*"value"\s*:\s*', '"fields":{', decoded)

    try:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        candidate = cleaned[start : end + 1] if (start != -1 and end != -1) else cleaned
        parsed = json.loads(candidate)
        fields = parsed.get("fields", parsed) if isinstance(parsed, dict) else {}
        if isinstance(fields, dict) and len(fields) >= 2:
            normed = {
                _normalize_key(k): _clean_val(_normalize_key(k), v)
                for k, v in fields.items()
                if k not in ("doc_type", "fields", "value")
            }
            return normed, 0.96
    except Exception:
        pass

    extracted = {}
    for m in re.finditer(r'"([a-zA-Z0-9_.\s-]+)"\s*:\s*("([^"]*)"|([0-9.]+))', cleaned):
        raw_k = m.group(1)
        if raw_k.strip() in ("doc_type", "fields", "value"):
            continue
        norm_k = _normalize_key(raw_k)
        val = m.group(3) if m.group(3) is not None else m.group(4)
        if norm_k and val is not None:
            extracted[norm_k] = _clean_val(norm_k, val)

    if extracted:
        return extracted, 0.92

    return extracted, 0.50


def extract_bundle_batch(doc_items: List[Tuple[str, Path]]) -> Dict[str, Tuple[Dict[str, Any], float]]:
    """Batches all 4 trade documents into a single Florence-2 forward pass, with low-RAM cloud fallback."""
    processor, model = _load_vlm()
    if model is None or processor is None:
        return {doc_type: _extract_from_pdf_text(img_path) for doc_type, img_path in doc_items}

    t0 = time.time()
    print(f"[Extractor] Starting batched VLM extraction for {len(doc_items)} documents on {_device}...")

    images = []
    for _, img_path in doc_items:
        img = Image.open(img_path).convert("RGB")
        if max(img.size) > 1024:
            img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        images.append(img)

    prompts = [TASK_PROMPT] * len(images)
    inputs = processor(text=prompts, images=images, padding=True, return_tensors="pt").to(_device)
    if _device.type == "cuda":
        inputs["pixel_values"] = inputs["pixel_values"].to(torch.float16)

    with torch.inference_mode():
        gen_ids = model.generate(
            input_ids=inputs["input_ids"],
            pixel_values=inputs["pixel_values"],
            max_new_tokens=280,
            num_beams=1,
            do_sample=False,
        )

    decoded_list = processor.batch_decode(gen_ids, skip_special_tokens=True)
    results = {}
    for (doc_type, img_path), raw_out in zip(doc_items, decoded_list):
        parsed_fields, conf = _parse_output(raw_out.strip())
        if len(parsed_fields) < 6:
            pdf_fields, _ = _extract_from_pdf_text(img_path)
            for k, v in pdf_fields.items():
                parsed_fields.setdefault(k, v)
        print(f"[Extractor] {doc_type} parsed {len(parsed_fields)} fields -> {parsed_fields}")
        results[doc_type] = (parsed_fields, conf)

    print(f"[Extractor] Batched extraction finished in {time.time() - t0:.2f}s.")
    return results


def extract_document_fields(image_path: Path, expected_doc_type: str) -> Tuple[Dict[str, Any], float]:
    res = extract_bundle_batch([(expected_doc_type, image_path)])
    return res[expected_doc_type]