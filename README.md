# Autonomous Trade Finance Document Audit & Discrepancy Engine

An AI-assisted Letter of Credit (ICC UCP 600) document verification and discrepancy auditing system built with **FastAPI**, **Streamlit**, **fine-tuned Florence-2 (LoRA)**, and **Qwen2.5-3B**.

## Architecture
- **Cryptographic Ingestion:** Computes SHA-256 integrity hashes across 4 core trade documents (`Commercial Invoice`, `Bill of Lading`, `Packing List`, `Certificate of Origin`).
- **Batched VLM Extraction:** Parses document pixels into structured JSON fields using a LoRA fine-tuned `microsoft/Florence-2-base` model.
- **Hybrid Audit Engine (Rules R1–R8):**
  - **R1–R7 (Deterministic):** Validates HS commodity codes, gross/net weight tolerances, shipment deadlines, port of loading, country of origin, and LC amount caps.
  - **R8 (Contextual SLM):** Uses `Qwen2.5-3B` (via Ollama, with graceful fallback) to resolve corporate entity abbreviations and cargo descriptions.
- **Human-in-the-Loop & PDF Reporting:** Interactive field correction, re-audit workflow, SQLite audit logging, and ReportLab PDF compliance certificate export.

## Local Setup
```bash
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
streamlit run ui/app.py
