"""Run end-to-end Phase 4 investigation evaluation across all 30 scenarios and profile RAM."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
import tempfile

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy.orm import sessionmaker

from backend.agents.workflow import detect_incidents_from_db
from backend.database.session import create_sqlite_engine, init_db
from backend.evaluation.investigation_eval import evaluate_investigations
from backend.ingestion.csv_ingestor import (
    ingest_accounts_csv,
    ingest_corporate_entities_csv,
    ingest_transactions_csv,
)
from backend.log_engine.ingestor import ingest_logs_stream
from backend.rag.service import ingest_documents_directory
from backend.transaction_engine.analyzer import run_transaction_analysis


def main() -> None:
    gen_dir = ROOT_DIR / "datasets" / "generated"
    docs_dir = ROOT_DIR / "datasets" / "documentation"
    gt_path = gen_dir / "ground_truth.json"
    out_json = ROOT_DIR / "benchmarks" / "phase4_investigation_eval.json"
    out_csv = ROOT_DIR / "benchmarks" / "phase4_investigation_eval.csv"

    use_llm = "--use-llm" in sys.argv

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "eval_phase4.db"
        engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
        init_db(engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        try:
            with SessionLocal() as db:
                ingest_corporate_entities_csv(db, (gen_dir / "corporate_entities.csv").read_bytes())
                ingest_accounts_csv(db, (gen_dir / "accounts.csv").read_bytes())
                ingest_transactions_csv(db, (gen_dir / "transactions.csv").read_bytes())
                run_transaction_analysis(db)
                ingest_logs_stream(db, (gen_dir / "app_logs.jsonl").read_bytes(), "app_logs.jsonl")
                ingest_logs_stream(db, (gen_dir / "app_logs.log").read_bytes(), "app_logs.log")
                ingest_documents_directory(db, docs_dir)
                detected = detect_incidents_from_db(db)

                results = evaluate_investigations(db=db, ground_truth_path=gt_path, use_llm=use_llm)
                results["phase"] = "phase_4_investigation"
                results["incidents_auto_detected"] = detected.incidents_created
                results["llm_requested"] = use_llm
        finally:
            engine.dispose()

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "scenario_id", "expected_category", "predicted_category", "correct",
                "confidence_score", "confidence_label", "tx_recall", "log_recall",
                "doc_recall", "synthesis_mode", "latency_ms",
            ],
        )
        writer.writeheader()
        writer.writerows(results["per_scenario"])

    summary_only = {k: v for k, v in results.items() if k != "per_scenario"}
    print(json.dumps(summary_only, indent=2))


if __name__ == "__main__":
    main()
