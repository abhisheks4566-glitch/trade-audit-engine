# Autonomous Trade Finance Document Audit Engine (Final Build)

Dual-mode, ICC UCP 600 Cross-Document Trade Finance Audit Engine in **7 clean files**.

## File Architecture
- `app.py` — FastAPI server, **7-table SQLite** database (`Bundle`, `Document`, `ExtractedField`, `Finding`, `Review`, `Report`, `AuditLog`), SHA-256 hashing, and ReportLab PDF export.
- `audit_engine.py` — Dual-mode extractor (`Florence-2 + LoRA` hook with 3-pass `PyMuPDF` fallback) and 8-rule ICC UCP 600 engine (`R1`–`R7` deterministic + `R8` `Ollama Qwen2.5-3B` / Deterministic Corporate-Suffix Matcher).
- `rules.yaml` — Externalized rule thresholds & dual-mode settings.
- `static/index.html`, `static/styles.css`, `static/app.js` — Minimalist 3-page black & white workstation.
- `test_audit.py` — Automated `pytest` verification suite.

## Run Commands
```powershell
pip install -r requirements.txt
pytest -v
uvicorn app:app --reload
```
Open **http://127.0.0.1:8000**.
