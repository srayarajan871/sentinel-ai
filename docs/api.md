# Sentinel AI — API Reference (Phase 2)

Base prefix: `/api/v1`

## System

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Check API status, SQLite connectivity, `fts5_available`, and `low_memory_mode`. |
| `GET` | `/api/v1/system/resources` | Report live process RSS/VMS and host memory metrics via `psutil`. |

## Ingestion

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/ingest/reference/entities` | Upload `corporate_entities.csv` (`multipart/form-data`). |
| `POST` | `/api/v1/ingest/reference/accounts` | Upload `accounts.csv` (`multipart/form-data`). |
| `POST` | `/api/v1/ingest/transactions` | Stream-ingest `transactions.csv`, recording malformed samples and duplicate `tx_id` findings. |
| `POST` | `/api/v1/ingest/logs` | Stream-ingest structured `.jsonl`/`.json` or plain-text `.log`/`.txt` application logs with SHA-256/`log_ref_id` deduplication. |
| `GET` | `/api/v1/ingest/runs` | Paginated ingestion audit history (`source_type`, `limit`, `offset`). |

## Transactions & Deterministic Analysis

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/transactions` | Paginated transaction explorer (`corporate_id`, `legal_entity_code`, `account_id`, `status`, `error_code`, `limit`, `offset`). |
| `GET` | `/api/v1/transactions/{tx_id}` | Retrieve a single transaction with payload and attached findings (`404` if missing). |
| `POST` | `/api/v1/transactions/analyze` | Execute deterministic rules (optional JSON scope: `corporate_id`, `tx_ids`). Preserves ingestion-time `DUPLICATE_TRANSACTION_ID` findings. |
| `GET` | `/api/v1/transactions/findings` | Paginated rule findings (`corporate_id`, `tx_id`, `rule_code`, `category`, `severity`, `limit`, `offset`). |

## Logs & Correlation (Phase 2)

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/logs` | Paginated log explorer (`level`, `classification`, `service`, `error_code`, `correlation_id`, `tx_id`, `corporate_id`, `raw_format`, `limit`, `offset`). |
| `GET` | `/api/v1/logs/stats` | Aggregated log counts by level, classification, service, error code, and raw format. |
| `GET` | `/api/v1/logs/groups` | Related log events grouped by `correlation_id` (`corporate_id`, `classification`, `min_events`, `limit`). |
| `GET` | `/api/v1/logs/correlate/{identifier}` | Correlate a `tx_id` or `correlation_id` against matching transactions, deterministic findings, and sibling log timeline (`404` if none). |

## Knowledge Base & RAG (Phase 3)

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/ingest/documents` | Extract, clean, chunk, and index a `.txt`, `.md`, or `.pdf` document into SQLite + FTS5 (`doc_id`, `title`, `service`). |
| `GET` | `/api/v1/documents` | Paginated list of ingested technical documents (`service`, `doc_type`, `limit`, `offset`). |
| `GET` | `/api/v1/documents/{doc_id}` | Retrieve document metadata and all indexed chunks (`404` if missing). |
| `GET` | `/api/v1/documents/search` | Search runbooks (`q`, `mode=fts|semantic|hybrid`, `top_k`). Gracefully falls back to `fts` if `hybrid` is requested before the vector index is built. |
| `GET` | `/api/v1/documents/index/status` | Report lightweight NumPy vector index status without loading ONNX model weights. |
| `POST` | `/api/v1/documents/index/build` | Encode chunks with lazy CPU ONNX `all-MiniLM-L6-v2` into `datasets/rag_index/` and unload model when `LOW_MEMORY_MODE=true`. |

## Incidents, Investigations & Approval (Phase 4)

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/incidents` | Paginated tracked incidents (`status`, `category`, `corporate_id`, `severity`). |
| `POST` | `/api/v1/incidents` | Create an incident manually. |
| `POST` | `/api/v1/incidents/detect` | Deterministically identify and group failing transactions/findings into idempotent incidents. |
| `GET` | `/api/v1/incidents/{incident_id}` | Retrieve a single incident (`404` if missing). |
| `GET` | `/api/v1/investigations/ollama/status` | Check local Ollama reachability and `qwen2.5:3b` model availability. |
| `POST` | `/api/v1/investigations/run` | Execute sequential 3-agent investigation (Triage -> Evidence -> RCA) with Ollama or clearly labelled deterministic fallback. |
| `GET` | `/api/v1/investigations` | Paginated investigation history (`incident_id`, `approval_status`, `error_category`, `synthesis_mode`). |
| `GET` | `/api/v1/investigations/{investigation_id}` | Full report, ordered agent steps, tool-call traces, confidence breakdown, and approval audit history. |
| `POST` | `/api/v1/investigations/{investigation_id}/decision` | Append-only human approval/rejection decision for proposed corrective actions (never auto-executes). |

All list endpoints cap `limit` at `200` (default `50`) to keep memory and payload sizes bounded.
