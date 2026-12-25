# Sentinel AI — Evaluation Methodology & Results

All metrics below come from reproducible scripts executed locally against fixed-seed synthetic data (`seed=42`). Ground-truth labels live exclusively in `datasets/generated/ground_truth.json` and are **never** loaded into SQLite operational tables or exposed to the investigation pipeline.

## Completed Benchmarks

### 1. Retrieval Evaluation — SQLite FTS5 Baseline (`benchmarks/phase3_retrieval_eval.json`)

- **Corpus:** 20 synthetic technical runbooks (`16` TXT + `4` PDF, `20` chunks)
- **Queries:** 30 scenario queries (without leaking `DOC-xxx` IDs)
- **Mode:** SQLite FTS5 BM25 (`onnxruntime` live semantic/hybrid pending Microsoft Visual C++ 2015–2022 Redistributable x64 on Windows)

| K | Precision@K | Recall@K |
| --- | --- | --- |
| `@1` | `0.7000` | `0.3500` |
| `@3` | `0.6333` | `0.9500` |
| `@5` | `0.4000` | `1.0000` |

- **MRR:** `0.8500`
- **Avg query latency:** `0.64 ms`
- **Peak RSS memory:** `75.88 MB`

### 2. End-to-End Investigation Evaluation (`benchmarks/phase4_investigation_eval.json`)

- **Scenarios:** 30 synthetic incident scenarios (`seed=42`)
- **Synthesis mode:** `deterministic_fallback` (30/30 — Ollama/Qwen 2.5 3B is not installed on this machine; mock LLM citation-grounding tests are run separately inside `pytest`)
- **Auto-detected incidents:** `30`

| Metric | Measured Value |
| --- | --- |
| Completion rate | `1.0000` (`30/30`) |
| Category accuracy | `1.0000` |
| Macro Precision / Recall / F1 | `1.0000` / `1.0000` / `1.0000` |
| Avg `tx_id` recall | `1.0000` |
| Avg `log_ref_id` recall | `1.0000` |
| Avg `doc_id` recall | `1.0000` |
| Ungrounded citations stripped | `0` |
| Unsupported claim rate | `0.0000` |
| Avg investigation latency | `3.82 ms` |
| Peak RSS memory | `84.16 MB` |

> **Methodology caveat (anti-overclaiming):** The `1.0` deterministic scores reflect a clean synthetic dataset with structured error codes (`ERR_*`) aligned to deterministic validation rules and runbook terminology. Real noisy production incidents without clean error codes would score lower. Live **Ollama + Qwen 2.5 3B** synthesis benchmarks (with real token latency, peak RAM, and hallucination checks) are tracked separately from both deterministic fallback runs and `mock_llm` unit tests.

## Mock vs. Real Inference Matrix

| Test / Benchmark | Engine | Status |
| --- | --- | --- |
| `pytest` (37 tests) | Deterministic rules + FTS5 + `DeterministicHashEmbedder` + `MockHallucinatingLLM` | **37 passed (7.49s)** |
| `scripts/evaluate_and_profile_phase3.py --fts-only` | Real SQLite FTS5 BM25 | **Verified** |
| `scripts/evaluate_and_profile_phase3.py` (ONNX) | Real ONNX `all-MiniLM-L6-v2` | Pending VC++ Redistributable x64 |
| `scripts/evaluate_phase4.py` | Real deterministic fallback + FTS5 | **Verified** |
| `scripts/evaluate_phase4.py --use-llm` | Real Ollama `qwen2.5:3b` | **Pending full 30-scenario run** |
| `scripts/evaluate_ollama_sample.py` | Real Ollama `qwen2.5:3b` (5 blind outages) | **Verified (`5/5` succeeded, `8.03 tok/s`)** |

### 3. Live Ollama `qwen2.5:3b` vs. Deterministic Benchmark (`benchmarks/phase5_ollama_live_eval.json`)

Measured locally on CPU-only Ollama `0.40.24` (`qwen2.5:3b`, `num_ctx=2048`, `keep_alive=0`, strictly sequential) across **5 blind simulated outages** (zero `error_code` on transactions, 18 unrelated noise logs each):

| Metric | Deterministic Fallback | Live Ollama `qwen2.5:3b` |
| --- | --- | --- |
| Blind scenarios tested | `5` | `5` |
| Valid structured synthesis | `5/5` | **`5/5` (`ollama_llm`)** |
| Root-cause category accuracy | `1.0000` | `1.0000` |
| Avg end-to-end latency | **`8.17 ms`** | `36,072.69 ms` (~36.1s incl. `keep_alive=0` reload) |
| Avg generated tokens | — | `289.8` tokens |
| Approx. throughput | — | `8.03 tok/s` |
| Ungrounded citations stripped | `0` | **`0`** |
| Backend Python peak RSS | `81.96 MB` | `81.96 MB` *(excludes separate Ollama process)* |
