# Sentinel AI — Architecture (Phase 1 Foundation)

Sentinel AI is a locally runnable, hardware-optimized enterprise incident investigation platform designed for **8 GB RAM** laptops with zero paid APIs and zero Docker requirement.

## Phase 1 Implemented Components

- **FastAPI Backend (`backend/main.py`):** Versioned REST API under `/api/v1` with lifespan SQLite + FTS5 initialization.
- **Configuration (`backend/core/config.py`):** `pydantic-settings` config defaulting to `LOW_MEMORY_MODE=true`, `EMBEDDING_BACKEND=onnx` (`all-MiniLM-L6-v2`), `VECTOR_BACKEND=numpy`, and `OLLAMA_NUM_CTX=2048` (RAG/LLM components are **not** loaded or installed in Phase 1).
- **Database Layer (`backend/database/`):** SQLite 3.49.1 configured with WAL mode, `foreign_keys=ON`, `busy_timeout=5000`, and `cache_size=-8000` (~8 MB cap). Initializes core tables plus `documents`, `document_chunks`, and the `document_chunks_fts` SQLite FTS5 virtual table for Phase 3.
- **Streaming CSV Ingestion (`backend/ingestion/csv_ingestor.py`):** Pure stdlib `csv.DictReader` + Pydantic validation (no `pandas`). Tracks malformed rows (bounded sample cap), detects intra-batch and cross-batch duplicate `tx_id`s, preserves `DUPLICATE_TRANSACTION_ID` findings, and stores audit rows in `ingestion_runs`.
- **Deterministic Transaction Engine (`backend/transaction_engine/`):** Pure Python rule evaluation (zero LLM calls) covering:
  - `INVALID_CORPORATE_ID` (unknown or inactive corporate ID)
  - `LEGAL_ENTITY_MISMATCH`
  - `DUPLICATE_TRANSACTION_ID` (recorded during ingestion and preserved across re-runs)
  - `MISSING_TRANSACTION_INFO`
  - `INVALID_ACCOUNT_REFERENCE` (unknown, inactive, or wrong corporate owner)
  - `AMOUNT_INCONSISTENCY` (non-positive, expected amount mismatch, or account currency mismatch)
  - `DOWNSTREAM_PROCESSING_FAILURE`
- **Synthetic Data & Ground-Truth Isolation (`scripts/generate_dataset.py`):** Fixed-seed (`seed=42`) generator emitting corporate entities, accounts, 2,000 transaction rows (1,985 unique + 15 injected duplicate rows), a shared 30-scenario manifest (`scenario_manifest.json`) for Phases 1–3, and an isolated `ground_truth.json` that is never loaded into SQLite or exposed to the investigation pipeline.

## Architecture Diagram (Target System)

```mermaid
flowchart TD
    UI["React + TS + Vite UI (Phase 6)"] --> API["FastAPI REST API (/api/v1)"]
    API --> ING["CSV Ingestion (Phase 1)"]
    ING --> DB[("SQLite + FTS5")]
    API --> TXE["Deterministic Transaction Rules (Phase 1)"]
    TXE --> DB
    API --> LOGE["Log Parser & Correlation (Phase 2)"]
    API --> RAG["SQLite FTS5 + ONNX all-MiniLM-L6-v2 + NumPy (Phase 3)"]
    API --> WF["Sequential 3-Agent State Machine + Ollama Qwen 2.5 3B (Phase 4)"]
    GT[("Isolated ground_truth.json")] --> EVAL["Evaluation Harness (Phase 5)"]
```

## Architecture Decisions & Trade-offs

| Decision | Rationale |
| --- | --- |
| Stdlib `csv` instead of `pandas` | Saves ~100–200 MB RAM and heavy wheel installs while ingesting 2,000 rows in ~1.2 s. |
| SQLite + FTS5 first; no FAISS in Phase 1 | Zero extra dependencies; FTS5 is compiled into Python 3.12's SQLite 3.49.1. |
| ONNX Runtime planned for Phase 3 | Avoids ~1.5–2.5 GB PyTorch / `sentence-transformers` footprint; paired with NumPy cosine search before deciding whether FAISS is justified. |
| Shared `scenario_manifest.json` | Keeps transaction IDs, correlation IDs, reserved log refs (173), and reserved doc IDs (20) aligned across Phases 1–3 without generating Phase 2/3 data prematurely. |
| Separate `ground_truth.json` | Prevents data leakage into operational tables and agent prompts. |

## Measured Phase 1 Profile

Measured via `scripts/profile_phase1.py` on Windows 11 / Python 3.12.10 (artifact: `benchmarks/phase1_profile.json`):

- **SQLite FTS5 available:** `true`
- **CSV ingestion (15 entities, 45 accounts, 2,000 tx rows):** `1198.8 ms`
- **Deterministic analysis (1,985 unique txs):** `162.34 ms`
- **Findings produced:** `478` findings across `273` transactions (`CRITICAL=70`, `HIGH=378`, `MEDIUM=30`)
- **Checkpointed SQLite DB size:** `1292.0 KB` (~1.26 MB)
- **Process RSS memory:** baseline `58.1 MB` -> post-ingest `63.39 MB` -> post-analysis `64.59 MB` (peak `64.59 MB`)

## Phase 2 Implemented Components (Log Analysis)

- **Log ORM Table (`logs`):** Stores parsed `log_ref_id`, SHA-256 `dedup_hash`, normalized `level`/`classification`, `service`, `correlation_id`, `tx_id`, `corporate_id`, `error_code`, `raw_format` (`json|text`), and metadata with composite indexes `(correlation_id, log_timestamp)` and `(service, level)`.
- **Parser & Classifier (`backend/log_engine/parser.py`):** Stdlib JSON + regex text parser handling field aliases, bracketed/simple text formats, ISO-8601 UTC normalization, fallback ID extraction (`CORR-*`, `TX-*`, `CORP*`, `ERR_*`, `LOG-*`), and severity classification (`error|warning|info|debug`).
- **Streaming Ingestor (`backend/log_engine/ingestor.py`):** Zero-dependency line-by-line ingestion supporting `.jsonl`, `.json`, `.log`, and `.txt` with deduplication (`log_ref_id` + `dedup_hash`) and bounded error samples.
- **Correlation Engine (`backend/log_engine/correlator.py`):** Aggregates log statistics, groups related events by `correlation_id`, and joins transactions, deterministic findings, and sibling logs across both `tx_id` and `correlation_id`.
- **Synthetic Log Generator (`scripts/generate_logs.py`):** Seeded (`seed=42`) generator aligned to `scenario_manifest.json` emitting **600 JSONL** (`app_logs.jsonl`) + **400 text** (`app_logs.log`) entries including all **173 reserved scenario log refs**. Does not read `ground_truth.json`.

### Measured Phase 2 Profile

Measured via `scripts/profile_phase2.py` (artifact: `benchmarks/phase2_profile.json`):

- **Total logs ingested:** `1,000` (`600` JSON + `400` text, `0` malformed, `0` duplicates)
- **Log ingestion time (1,000 entries):** `138.31 ms`
- **Stats + event groups + correlation query time:** `17.94 ms`
- **Combined checkpointed SQLite DB size (Phases 1 + 2):** `2320.0 KB` (~2.27 MB)
- **Process RSS memory:** baseline `58.52 MB` -> post-tx `65.77 MB` -> post-log `67.27 MB` (peak `67.27 MB`)

## Phase 3 Implemented Components (RAG & Document Retrieval)

- **Document Corpus (`scripts/generate_docs.py`):** 20 synthetic technical runbooks (`DOC-001`..`DOC-020`: 16 `.txt` + 4 valid `.pdf` files generated with pure Python PDF 1.4 writer) aligned to `scenario_manifest.json` via `datasets/documentation/catalog.json`. Never reads `ground_truth.json`.
- **Extractor & Chunker (`backend/rag/extractor.py`, `chunker.py`):** Pure-Python `pypdf` + UTF-8 extraction, whitespace cleanup, and deterministic overlapping word chunking (`chunk_size_words=160`, `overlap_words=30`).
- **SQLite FTS5 Retriever (`backend/rag/fts_retriever.py`):** BM25 keyword retrieval with safe query sanitization and normalized `[0, 1]` scores.
- **Lazy ONNX Embedder (`backend/rag/embedder.py`):** CPU-only `onnxruntime` + `tokenizers` wrapper for `all-MiniLM-L6-v2` (zero PyTorch / `sentence-transformers`), preferring compact quantized ONNX (`onnx/model_quint8_avx2.onnx`), `intra_op_num_threads=2`, batch encoding, and explicit `unload()` (`gc.collect()`).
- **NumPy Vector Store (`backend/rag/vector_store.py`):** Exact cosine similarity over L2-normalized `float32` vectors stored on disk (`embeddings.npy` + `chunk_ids.json`); zero FAISS required.
- **Hybrid Search (`backend/rag/service.py`):** Reciprocal Rank Fusion (`k=60`) blending FTS5 + semantic rankings with full source attribution (`doc_id`, `chunk_id`, `title`, `score`, `retrieval_method`) and graceful `fts` fallback if the vector index has not been built yet.
- **Retrieval Evaluation (`backend/evaluation/retrieval_eval.py`):** Computes Precision@K, Recall@K, MRR, and latency against isolated `ground_truth.json`.

### Measured Phase 3 Baseline (FTS5 Only — Real ONNX Pending VC++ Runtime)

Measured via `scripts/evaluate_and_profile_phase3.py --fts-only` (artifact: `benchmarks/phase3_retrieval_eval.json`):

- **Documents ingested:** `20` (`16` TXT + `4` PDF, `0` errors, `20` chunks) in `37.24 ms`
- **SQLite + FTS5 DB size:** `308.0 KB`
- **FTS5 MRR (30 scenarios):** `0.85` (`avg_latency_ms = 0.64 ms`)
- **FTS5 Precision / Recall:** `@1: 0.70 / 0.35`, `@3: 0.6333 / 0.95`, `@5: 0.40 / 1.00`
- **Peak RSS memory (FTS5 only):** `75.88 MB`
- **Pending live ONNX prerequisite:** `onnxruntime` failed to import `onnxruntime_pybind11_state` because Windows lacks Microsoft Visual C++ 2015–2022 Redistributable x64 DLLs (`vcruntime140.dll`, `vcruntime140_1.dll`, `msvcp140.dll` absent in `C:\Windows\System32`). Live ONNX semantic & hybrid metrics have **not** been fabricated and will be recorded once the runtime is installed.

## Phase 4 Implemented Components (Investigation Engine)

- **Sequential 3-Agent State Machine (`backend/agents/workflow.py`):** Explicit state transitions (`RECEIVED->TRIAGED->EVIDENCE_GATHERED->AWAITING_APPROVAL`) executing **sequentially** with zero concurrent LLM calls:
  1. `triage_agent`: Extracts `CORP*`, `TX-*`, `CORR-*`, `ERR_*`, services, and suspected categories from user query.
  2. `evidence_investigation_agent`: Invokes explicit typed tools ([tools.py](../backend/agents/tools.py)) for transactions, deterministic findings, correlated logs, and FTS5 documentation.
  3. `root_cause_analysis_agent`: Uses local Ollama + `qwen2.5:3b` via zero-dependency [ollama_client.py](../backend/core/ollama_client.py) (single-request lock, `num_ctx=2048`, `keep_alive=0`) when reachable, otherwise falls back explicitly to `deterministic_fallback` with `fallback_reason`.
- **Transparent Confidence & Grounding (`backend/agents/classifier.py`):** Weighted heuristic evidence score (`0.40 * rule_strength + 0.35 * log_coverage + 0.25 * doc_support`), explicitly labelled *not a calibrated probability*. Strips any ungrounded `doc_id` not retrieved by Agent 2. Returns `insufficient_evidence` instead of inventing explanations when evidence is absent.
- **Human Approval Audit Trail (`approval_history` table):** Append-only approve/reject records with reviewer & feedback. All corrective recommendations are marked `manual_approval_required`.
- **Measured Phase 4 Profile (`benchmarks/phase4_investigation_eval.json`):** 30/30 scenarios completed in `3.82 ms` avg latency, `84.16 MB` peak RSS, `30` incidents auto-detected (`deterministic_fallback` mode; full caveats in `docs/evaluation.md`).

## Phase 5–7 Implemented Components (Live Simulator, Live Ollama & Command-Centre UI)

- **Blind Live Incident Simulator (`backend/ingestion/simulator.py`):** Emits failing transactions with `error_code=None`, auto-writes correlated microservice logs + 18 background noise logs directly into SQLite, and opens unlabelled incidents (`category=None`, `primary_service=None`).
- **Live Ollama `qwen2.5:3b` Benchmark (`scripts/evaluate_ollama_sample.py`, `benchmarks/phase5_ollama_live_eval.json`):** `5/5` blind outages synthesized (`ollama_llm`), `1.00` accuracy, `8.03 tok/s`, `36.1s` avg latency (vs. `8.17 ms` deterministic), `0` ungrounded citations stripped, `81.96 MB` Python RSS.
- **Benchmarks API (`backend/api/evaluation.py`):** Exposes `GET /api/v1/evaluation/benchmarks` serving real measured JSON profiles and the Mock vs. Real Inference Matrix.
- **Futuristic Command-Centre Frontend (`frontend/`):** React + TypeScript + Vite with a custom HiDPI Canvas 3D Sentinel Core (`SentinelCore.tsx`, zero Three.js bloat), floating top command dock, bottom telemetry rail, and 8 views (`CORE`, `INCIDENTS`, `INVESTIGATE`, `LEDGER`, `TELEMETRY`, `ARCHIVE`, `EVAL`, `INGEST`).
