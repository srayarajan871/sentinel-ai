# Sentinel AI

A hardware-optimized, zero-budget enterprise incident investigation platform designed to run locally on **8 GB RAM** Windows machines using FastAPI, SQLite + FTS5, ONNX Runtime (`all-MiniLM-L6-v2`, planned Phase 3), and Ollama (`qwen2.5:3b`, planned Phase 4).

> **Current Status:** Complete end-to-end system verified — Backend (Phases 1–4 + Live Blind Outage Simulator + Benchmarks API), Futuristic 3D Command-Centre UI (`CORE`..`INGEST` + `EVAL`), and **live local Ollama `qwen2.5:3b`** inference (`5/5` blind outages synthesized with `0` ungrounded citations). Optional ONNX `all-MiniLM-L6-v2` semantic/hybrid benchmark awaits Microsoft Visual C++ 2015–2022 Redistributable x64 on Windows.

## Requirements (Phase 1)

- Python 3.12 (verified with `3.12.10` and SQLite `3.49.1` with FTS5)
- No Docker, no paid APIs, no PyTorch, no FAISS, no Ollama required for Phase 1

## Local Setup (Windows PowerShell)

```powershell
git clone <your-repo-url>
cd sentinel-ai
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## Generate Deterministic Datasets (Phases 1 & 2)

```powershell
.\.venv\Scripts\python.exe scripts\generate_dataset.py --seed 42 --transactions 2000 --scenarios 30
.\.venv\Scripts\python.exe scripts\generate_logs.py --seed 42 --total-logs 1000 --json-ratio 0.6
```

Outputs under `datasets/generated/`:
- `corporate_entities.csv` (15 records)
- `accounts.csv` (45 records)
- `transactions.csv` (2,000 rows: 1,985 unique + 15 injected duplicates)
- `app_logs.jsonl` (600 structured JSON entries)
- `app_logs.log` (400 plain-text structured entries)
- `scenario_manifest.json` (shared 30-scenario ID contract for Phases 1–3)
- `ground_truth.json` (evaluation-only; strictly isolated from SQLite and the investigation pipeline)

## Run Tests & Profiles

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts\profile_phase1.py
.\.venv\Scripts\python.exe scripts\profile_phase2.py
```

### Actual Test & Profile Results

- **Backend pytest (Phases 1–4 + Simulator + Benchmarks):** `40 passed, 1 warning in 8.28s`
- **Frontend build (`npm.cmd run build`):** `tsc --noEmit && vite build` passed with zero errors (`dist/assets/index-*.js` 236.98 kB / 69.05 kB gzip, CSS 17.45 kB / 4.38 kB gzip)
- **Live Ollama `qwen2.5:3b` blind benchmark (`benchmarks/phase5_ollama_live_eval.json`):** `5/5` blind outages synthesized (`ollama_llm`), `0` ungrounded citations stripped, `289.8` avg tokens, `8.03 tok/s`, `36.1s` avg latency (vs. `8.17 ms` deterministic fallback), `81.96 MB` Python RSS
- **Phase 1 profile (`benchmarks/phase1_profile.json`):** CSV ingest `1198.8 ms`, deterministic analysis `162.34 ms`, peak RSS `64.59 MB`, DB `1292.0 KB`
- **Phase 2 profile (`benchmarks/phase2_profile.json`):** 1,000-log ingest `138.31 ms`, stats/groups/correlation `17.94 ms`, peak RSS `67.27 MB`, combined DB `2320.0 KB`
- **Phase 3 FTS5 baseline (`benchmarks/phase3_retrieval_eval.json`):** 20 docs (16 TXT + 4 PDF) ingested in `37.24 ms`, MRR `0.85`, Recall@3 `0.95`, Recall@5 `1.00`, avg latency `0.64 ms`, peak RSS `75.88 MB`
- **Phase 4 evaluation (`benchmarks/phase4_investigation_eval.json`, `deterministic_fallback`):** 30/30 scenarios completed, category accuracy/macro-F1 `1.00` (see caveats in [Evaluation Docs](docs/evaluation.md)), avg latency `3.82 ms`, peak RSS `84.16 MB`

## Start Full-Stack Demo (Backend + Frontend)

```powershell
# 1. Seed the local SQLite database (idempotent)
.\.venv\Scripts\python.exe scripts\seed_demo.py

# 2. Start FastAPI backend (Terminal 1)
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# 3. Install & start React + Vite frontend (Terminal 2)
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:5173` (API docs at `http://127.0.0.1:8000/docs`).
Vite proxies `/api` requests directly to `http://127.0.0.1:8000`.

## Documentation

- [Architecture & Decisions](docs/architecture.md)
- [API Reference](docs/api.md)
- [Evaluation Methodology & Results](docs/evaluation.md)

## Known Limitations (Phase 2)

- Technical document ingestion and FTS5/ONNX RAG (Phase 3), Ollama sequential agents (Phase 4), evaluation benchmarks (Phase 5), and frontend UI (Phase 6) are pending.
- This project simulates a fintech/banking incident environment with synthetic data and makes no claims of production enterprise integration.
