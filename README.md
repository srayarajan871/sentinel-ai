# Sentinel AI

An offline-capable fintech incident investigation platform built with **FastAPI**, **SQLite + FTS5**, **Ollama (`qwen2.5:3b`)**, and **React + TypeScript**. Designed to run locally on standard laptops (tested against an 8 GB RAM budget) without Docker or paid cloud APIs.

Sentinel AI correlates failing financial transactions, JSONL/text application logs, and technical runbooks into evidence-backed root-cause reports with transparent confidence scoring and a mandatory human approval gate.

---

## Key Capabilities

- **Deterministic Transaction Engine:** Validates incoming CSV batches and ledger records against 7 rules (`INVALID_CORPORATE_ID`, `LEGAL_ENTITY_MISMATCH`, `DUPLICATE_TRANSACTION_ID`, `MISSING_TRANSACTION_INFO`, `INVALID_ACCOUNT_REFERENCE`, `AMOUNT_INCONSISTENCY`, and `DOWNSTREAM_PROCESSING_FAILURE`).
- **Log Ingestion & Correlation:** Parses structured JSONL and plain-text logs, classifies severities, and links sibling events across `tx_id` and `correlation_id`.
- **Technical Runbook Retrieval (RAG):** Extracts and chunks `.txt`, `.md`, and `.pdf` runbooks into SQLite FTS5 (`BM25`), with optional ONNX Runtime (`all-MiniLM-L6-v2`) + NumPy cosine hybrid retrieval.
- **Sequential 3-Agent Investigation Workflow:**
  1. **Triage Agent** — scopes corporate, transaction, and correlation IDs from the user's question.
  2. **Evidence Agent** — queries SQLite findings, correlated logs, and FTS5 documentation using typed tools.
  3. **Root Cause Analysis Agent** — synthesizes findings via local **Ollama (`qwen2.5:3b`)** when available, or falls back transparently to deterministic synthesis (`deterministic_fallback`).
- **Blind Live Outage Simulator:** Emits failing transactions with `error_code = null` alongside noisy microservice logs so investigations can be tested end-to-end without manual file uploads.
- **Human Approval Gate:** Every corrective recommendation is marked `manual_approval_required` and recorded in an append-only `approval_history` audit trail.
- **Command-Centre UI (`CORE` · `INCIDENTS` · `INVESTIGATE` · `EVAL` · `INGEST`):** Interactive 3D Canvas core visualization, clickable severity/category filters, inline telemetry log inspector, full investigation dossiers, and live benchmark reporting.

---

## Quick Start (Windows PowerShell)

```powershell
git clone https://github.com/srayarajan871/sentinel-ai.git
cd sentinel-ai

# 1. Backend environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Seed SQLite with the synthetic demo dataset (idempotent)
.\.venv\Scripts\python.exe scripts\seed_demo.py

# 3. Start FastAPI backend (Terminal 1)
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# 4. Start React + Vite frontend (Terminal 2)
cd frontend
npm.cmd install
npm.cmd run dev
```

Open **`http://localhost:5173`** (API OpenAPI docs: **`http://127.0.0.1:8000/docs`**).

### Optional: Enable Local LLM Synthesis (`qwen2.5:3b`)
Install [Ollama](https://ollama.com), pull the 3B model, and Sentinel AI will automatically switch from `FALLBACK` to live **`LLM:3B`**:
```powershell
ollama pull qwen2.5:3b
```

