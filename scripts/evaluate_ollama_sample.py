"""Run real sequential Ollama qwen2.5:3b vs deterministic benchmark on 5 blind outages.

Measures actual:
  - synthesis_mode ('ollama_llm' vs 'deterministic_fallback')
  - category discovery accuracy (zero error_code on simulated transactions)
  - end-to-end latency (ms)
  - generated tokens & tokens/sec
  - ungrounded citations stripped
  - peak process RSS (backend + client)

Saves real results to benchmarks/phase5_ollama_live_eval.json.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy.orm import sessionmaker

from backend.agents.workflow import run_investigation
from backend.core.ollama_client import OllamaClient
from backend.core.resource_monitor import capture_memory_snapshot
from backend.database.session import create_sqlite_engine, init_db
from backend.ingestion.csv_ingestor import ingest_accounts_csv, ingest_corporate_entities_csv
from backend.ingestion.simulator import FAULT_PROFILES, simulate_live_incident
from backend.rag.service import ingest_documents_directory
from backend.schemas.investigation import InvestigationRunRequest


def main() -> None:
    client = OllamaClient()
    avail, reason = client.is_available()
    if not avail:
        raise SystemExit(f"Ollama/model unavailable: {reason}")

    gen_dir = ROOT_DIR / "datasets" / "generated"
    docs_dir = ROOT_DIR / "datasets" / "documentation"
    out_json = ROOT_DIR / "benchmarks" / "phase5_ollama_live_eval.json"

    rows: list[dict] = []
    llm_latencies: list[float] = []
    det_latencies: list[float] = []
    tokens_list: list[int] = []
    ungrounded_total = 0
    ollama_used_count = 0
    correct_llm = 0
    correct_det = 0
    peak_rss = capture_memory_snapshot().process_rss_mb or 0.0

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "eval_ollama_live.db"
        engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
        init_db(engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        try:
            with SessionLocal() as db:
                ingest_corporate_entities_csv(db, (gen_dir / "corporate_entities.csv").read_bytes())
                ingest_accounts_csv(db, (gen_dir / "accounts.csv").read_bytes())
                ingest_documents_directory(db, docs_dir)

                for fault_key in sorted(FAULT_PROFILES.keys()):
                    sim = simulate_live_incident(
                        db=db,
                        scenario_key=fault_key,
                        corporate_id="CORP102",
                        tx_count=3,
                        noise_logs=18,
                    )
                    inc = sim["incident"]

                    # 1. Deterministic baseline
                    t0 = time.perf_counter()
                    det_rep = run_investigation(
                        db=db,
                        request=InvestigationRunRequest(
                            incident_id=inc.incident_id,
                            query=inc.query,
                            corporate_id="CORP102",
                            use_llm=False,
                            top_k_docs=3,
                        ),
                    )
                    det_ms = round((time.perf_counter() - t0) * 1000, 2)
                    det_latencies.append(det_ms)
                    if det_rep.error_category == fault_key:
                        correct_det += 1

                    # 2. Live Ollama qwen2.5:3b (strictly sequential!)
                    t1 = time.perf_counter()
                    llm_rep = run_investigation(
                        db=db,
                        request=InvestigationRunRequest(
                            incident_id=inc.incident_id,
                            query=inc.query,
                            corporate_id="CORP102",
                            use_llm=True,
                            top_k_docs=3,
                        ),
                        llm_provider=client,
                    )
                    llm_ms = round((time.perf_counter() - t1) * 1000, 2)
                    llm_latencies.append(llm_ms)

                    cur_rss = capture_memory_snapshot().process_rss_mb or 0.0
                    peak_rss = max(peak_rss, cur_rss)

                    if llm_rep.synthesis_mode == "ollama_llm":
                        ollama_used_count += 1
                    if llm_rep.error_category == fault_key:
                        correct_llm += 1
                    ungrounded_total += llm_rep.ungrounded_citations_stripped
                    tok = llm_rep.tokens_generated or 0
                    if tok > 0:
                        tokens_list.append(tok)

                    rows.append(
                        {
                            "fault_key": fault_key,
                            "incident_id": inc.incident_id,
                            "det_category": det_rep.error_category,
                            "det_latency_ms": det_ms,
                            "llm_category": llm_rep.error_category,
                            "llm_synthesis_mode": llm_rep.synthesis_mode,
                            "llm_fallback_reason": llm_rep.fallback_reason,
                            "llm_latency_ms": llm_ms,
                            "llm_tokens_generated": tok,
                            "ungrounded_citations_stripped": llm_rep.ungrounded_citations_stripped,
                            "llm_summary_excerpt": llm_rep.summary[:220],
                        }
                    )
        finally:
            engine.dispose()

    n = max(1, len(rows))
    avg_llm_ms = round(sum(llm_latencies) / n, 2)
    avg_tokens = round(sum(tokens_list) / max(1, len(tokens_list)), 1) if tokens_list else 0.0
    result = {
        "phase": "phase_5_ollama_live_eval",
        "model_name": client.model_name,
        "num_ctx": client.num_ctx,
        "blind_scenarios_tested": len(rows),
        "ollama_llm_succeeded": ollama_used_count,
        "deterministic_accuracy": round(correct_det / n, 4),
        "llm_pipeline_accuracy": round(correct_llm / n, 4),
        "avg_deterministic_latency_ms": round(sum(det_latencies) / n, 2),
        "avg_ollama_latency_ms": avg_llm_ms,
        "avg_tokens_generated": avg_tokens,
        "approx_tokens_per_sec": round((avg_tokens / (avg_llm_ms / 1000.0)), 2) if avg_llm_ms > 0 and avg_tokens > 0 else 0.0,
        "ungrounded_citations_stripped": ungrounded_total,
        "python_peak_rss_mb": round(peak_rss, 2),
        "note": "Real sequential local Ollama inference (no mocks). python_peak_rss_mb excludes the separate Ollama server process.",
        "results": rows,
    }

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    summary = {k: v for k, v in result.items() if k != "results"}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
