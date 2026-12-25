"""Measure actual Phase 2 log ingestion, stats, correlation latency, and RSS memory."""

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

from backend.core.resource_monitor import capture_memory_snapshot
from backend.database.session import create_sqlite_engine, init_db
from backend.ingestion.csv_ingestor import (
    ingest_accounts_csv,
    ingest_corporate_entities_csv,
    ingest_transactions_csv,
)
from backend.log_engine.correlator import correlate_by_identifier, get_log_stats, group_related_events
from backend.log_engine.ingestor import ingest_logs_stream
from backend.transaction_engine.analyzer import run_transaction_analysis


def profile_phase2(dataset_dir: Path, output_json: Path) -> dict:
    """Ingest Phase 1 + Phase 2 datasets into SQLite and record real metrics."""
    baseline = capture_memory_snapshot()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "profile_phase2.db"
        engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
        fts5_ok = init_db(engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        with SessionLocal() as db:
            ingest_corporate_entities_csv(db, (dataset_dir / "corporate_entities.csv").read_bytes())
            ingest_accounts_csv(db, (dataset_dir / "accounts.csv").read_bytes())
            ingest_transactions_csv(db, (dataset_dir / "transactions.csv").read_bytes())
            run_transaction_analysis(db)
            post_tx_mem = capture_memory_snapshot()

            t0 = time.perf_counter()
            r_jsonl = ingest_logs_stream(db, (dataset_dir / "app_logs.jsonl").read_bytes(), "app_logs.jsonl")
            r_text = ingest_logs_stream(db, (dataset_dir / "app_logs.log").read_bytes(), "app_logs.log")
            ingest_logs_ms = round((time.perf_counter() - t0) * 1000, 2)
            post_log_mem = capture_memory_snapshot()

            t1 = time.perf_counter()
            stats = get_log_stats(db)
            groups = group_related_events(db, limit=50)
            corr = correlate_by_identifier(db, "TX-000001")
            query_ms = round((time.perf_counter() - t1) * 1000, 2)

        with engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE);")
        db_size_kb = round(db_path.stat().st_size / 1024, 2)
        engine.dispose()

    rss_vals = [m.process_rss_mb for m in (baseline, post_tx_mem, post_log_mem) if m.process_rss_mb is not None]
    result = {
        "phase": "phase_2_log_analysis",
        "fts5_available": fts5_ok,
        "dataset": {
            "logs_jsonl_inserted": r_jsonl.ingestion_run.records_inserted,
            "logs_text_inserted": r_text.ingestion_run.records_inserted,
            "total_logs": stats.total_logs,
            "duplicates_skipped": r_jsonl.ingestion_run.duplicates_skipped + r_text.ingestion_run.duplicates_skipped,
            "malformed_count": r_jsonl.ingestion_run.malformed_count + r_text.ingestion_run.malformed_count,
            "sqlite_db_size_kb": db_size_kb,
        },
        "timings_ms": {
            "log_ingestion_1000_ms": ingest_logs_ms,
            "stats_groups_and_correlation_ms": query_ms,
        },
        "memory_mb": {
            "baseline_rss_mb": baseline.process_rss_mb,
            "post_tx_rss_mb": post_tx_mem.process_rss_mb,
            "post_log_rss_mb": post_log_mem.process_rss_mb,
            "peak_observed_rss_mb": max(rss_vals) if rss_vals else None,
        },
        "log_stats": stats.model_dump(),
        "sample_correlation": {
            "identifier": corr.identifier,
            "total_logs_matched": corr.summary.total_logs_matched,
            "error_count": corr.summary.error_count,
            "warning_count": corr.summary.warning_count,
            "top_groups_returned": len(groups),
        },
    }

    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> None:
    dataset_dir = ROOT_DIR / "datasets" / "generated"
    output_json = ROOT_DIR / "benchmarks" / "phase2_profile.json"
    print(json.dumps(profile_phase2(dataset_dir, output_json), indent=2))


if __name__ == "__main__":
    main()
