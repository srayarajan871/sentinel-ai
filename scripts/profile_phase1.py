"""Measure actual Phase 1 ingestion, analysis latency, and RSS memory usage."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.resource_monitor import capture_memory_snapshot
from backend.database.session import create_sqlite_engine, init_db
from backend.ingestion.csv_ingestor import (
    ingest_accounts_csv,
    ingest_corporate_entities_csv,
    ingest_transactions_csv,
)
from backend.transaction_engine.analyzer import run_transaction_analysis
from sqlalchemy.orm import sessionmaker


def profile_phase1(dataset_dir: Path, output_json: Path) -> dict:
    """Ingest real Phase 1 CSVs into a fresh SQLite DB and record measured metrics."""
    baseline_mem = capture_memory_snapshot()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "profile_sentinel.db"
        engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
        fts5_ok = init_db(engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        with SessionLocal() as db:
            t0 = time.perf_counter()
            ent_res = ingest_corporate_entities_csv(
                db, (dataset_dir / "corporate_entities.csv").read_bytes(), "corporate_entities.csv"
            )
            acct_res = ingest_accounts_csv(
                db, (dataset_dir / "accounts.csv").read_bytes(), "accounts.csv"
            )
            tx_res = ingest_transactions_csv(
                db, (dataset_dir / "transactions.csv").read_bytes(), "transactions.csv"
            )
            ingest_ms = round((time.perf_counter() - t0) * 1000, 2)
            post_ingest_mem = capture_memory_snapshot()

            analysis = run_transaction_analysis(db)
            post_analysis_mem = capture_memory_snapshot()

        with engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE);")
        db_size_kb = round(db_path.stat().st_size / 1024, 2)
        engine.dispose()

    rss_values = [
        m.process_rss_mb
        for m in (baseline_mem, post_ingest_mem, post_analysis_mem)
        if m.process_rss_mb is not None
    ]

    result = {
        "phase": "phase_1_foundation",
        "fts5_available": fts5_ok,
        "dataset": {
            "corporate_entities": ent_res.ingestion_run.records_inserted,
            "accounts": acct_res.ingestion_run.records_inserted,
            "transaction_rows_received": tx_res.ingestion_run.records_received,
            "unique_transactions_inserted": tx_res.ingestion_run.records_inserted,
            "duplicates_skipped": tx_res.ingestion_run.duplicates_skipped,
            "malformed_count": tx_res.ingestion_run.malformed_count,
            "sqlite_db_size_kb": db_size_kb,
        },
        "timings_ms": {
            "total_csv_ingestion_ms": ingest_ms,
            "deterministic_analysis_ms": analysis.duration_ms,
        },
        "memory_mb": {
            "baseline_rss_mb": baseline_mem.process_rss_mb,
            "post_ingest_rss_mb": post_ingest_mem.process_rss_mb,
            "post_analysis_rss_mb": post_analysis_mem.process_rss_mb,
            "peak_observed_rss_mb": max(rss_values) if rss_values else None,
        },
        "findings_summary": {
            "transactions_with_findings": analysis.transactions_with_findings,
            "total_findings": analysis.total_findings,
            "by_rule_code": analysis.by_rule_code,
            "by_severity": analysis.by_severity,
        },
    }

    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> None:
    dataset_dir = ROOT_DIR / "datasets" / "generated"
    output_json = ROOT_DIR / "benchmarks" / "phase1_profile.json"
    result = profile_phase1(dataset_dir, output_json)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
