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

---

## Verification & Benchmarks

All metrics below are measured locally from scripts in `scripts/` and saved under `benchmarks/`:

- **Automated Test Suite (`.\.venv\Scripts\python.exe -m pytest`):** `41 passed` (unit, API integration, and blind simulator tests; zero external LLM dependencies required)
- **Frontend Build (`npm.cmd run build`):** `tsc --noEmit && vite build` passed with `0` errors (`226.77 kB` JS / `67.24 kB` gzip)
- **SQLite FTS5 Retrieval (`benchmarks/phase3_retrieval_eval.json`):** `MRR 0.85`, `Recall@3 0.95`, `Recall@5 1.00`, `0.64 ms` avg query latency across 20 runbooks (`16` TXT + `4` PDF)
- **Live Ollama `qwen2.5:3b` Blind Eval (`benchmarks/phase5_ollama_live_eval.json`):** `5/5` blind outages synthesized (`ollama_llm`), `0` ungrounded citations stripped, `8.03 tok/s`, `36.1s` avg latency on CPU (`num_ctx=2048`, `keep_alive=0`), `81.96 MB` Python RSS *(excludes separate Ollama server process)*
- **30-Scenario Deterministic Eval (`benchmarks/phase4_investigation_eval.json`):** `30/30` completed, `3.82 ms` avg latency, `84.16 MB` peak RSS *(see methodology & caveats in [docs/evaluation.md](docs/evaluation.md))*

---

## Documentation

- [Architecture & Design Decisions](docs/architecture.md)
- [REST API Reference](docs/api.md)
- [Evaluation Methodology & Results](docs/evaluation.md)

---

## Current Limitations

- This project simulates a fintech incident environment using deterministic synthetic data (`seed=42`) and makes no claims of production banking integration.
- Live ONNX Runtime (`all-MiniLM-L6-v2`) semantic/hybrid retrieval requires installing Microsoft Visual C++ 2015–2022 Redistributable (x64) on Windows; when unavailable, retrieval runs cleanly on the SQLite FTS5 baseline.
- Full 30-scenario evaluation was benchmarked on `deterministic_fallback`, while live `qwen2.5:3b` inference was benchmarked across all 5 blind outage profiles.
