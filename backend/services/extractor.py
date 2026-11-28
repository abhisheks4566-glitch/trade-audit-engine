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
_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
_dtype = torch.float16 if _device.type == "cuda" else torch.float32


def convert_to_image(file_path: Path) -> Path:
    """Renders page 1 of a PDF at 130 DPI to PNG."""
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
    """Loads Florence-2-base + LoRA adapter once into GPU/CPU memory."""
    global _processor, _model
    if _model is not None:
        return _processor, _model

    print(f"[Extractor] Loading Florence-2 VLM on {_device} ({_dtype})...")
    source = str(LORA_DIR) if LORA_DIR.exists() else BASE_MODEL_ID
    _processor = AutoProcessor.from_pretrained(source, trust_remote_code=True)
    base = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL_ID,
        torch_dtype=_dtype,
        attn_implementation="eager",
        trust_remote_code=True,
    ).to(_device)

    if LORA_DIR.exists():
        _model = PeftModel.from_pretrained(base, str(LORA_DIR)).to(_device)
    else:
        _model = base

    _model.eval()
    print("[Extractor] Florence-2 VLM ready.")
    return _processor, _model


def warmup_vlm():
    """Called at FastAPI startup so first user request has zero cold-start delay."""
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


def _parse_output(decoded: str) -> Tuple[Dict[str, Any], float]:
    # Fix LoRA quirk where `"fields":{"value":"key":` is emitted instead of `"fields":{"key":`
    cleaned = re.sub(r'"fields"\s*:\s*\{\s*"value"\s*:\s*', '"fields":{', decoded)

    # 1. Try strict JSON parse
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

    # 2. Regex JSON key-value salvage (handles dots, spaces, hyphens, or unquoted numbers)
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

    # 3. Line-by-line key:value fallback (only for non-JSON text)
    if "{" not in cleaned:
        for line in cleaned.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                norm_k = _normalize_key(k)
                if norm_k:
                    extracted[norm_k] = _clean_val(norm_k, v)

    return extracted, (0.80 if extracted else 0.50)


def extract_bundle_batch(doc_items: List[Tuple[str, Path]]) -> Dict[str, Tuple[Dict[str, Any], float]]:
    """Batches all 4 trade documents into a single Florence-2 forward pass."""
    processor, model = _load_vlm()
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
    for (doc_type, _), raw_out in zip(doc_items, decoded_list):
        parsed_fields, conf = _parse_output(raw_out.strip())
        print(f"[Extractor] {doc_type} parsed {len(parsed_fields)} fields -> {parsed_fields}")
        results[doc_type] = (parsed_fields, conf)

    print(f"[Extractor] Batched extraction finished in {time.time() - t0:.2f}s.")
    return results


def extract_document_fields(image_path: Path, expected_doc_type: str) -> Tuple[Dict[str, Any], float]:
    """Single-document wrapper preserved for backwards compatibility."""
    res = extract_bundle_batch([(expected_doc_type, image_path)])
    return res[expected_doc_type]