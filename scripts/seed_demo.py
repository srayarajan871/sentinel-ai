"""Idempotent demo database bootstrapper using existing synthetic datasets.

Loads:
  - 15 corporate entities & 45 accounts
  - 2,000 transaction rows (1,985 unique + 15 duplicate findings)
  - Deterministic transaction rule findings
  - 1,000 application logs (600 JSONL + 400 text)
  - 20 technical runbooks (16 TXT + 4 PDF) indexed in SQLite FTS5
  - Auto-detected incidents grouped by corporate_id and error code
  - 3 sample investigations (deterministic fallback mode) ready for UI review

Never reads ground_truth.json.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import func, select

from backend.agents.workflow import detect_incidents_from_db, run_investigation
from backend.database.models import Incident, Investigation
from backend.database.session import SessionLocal, init_db
from backend.ingestion.csv_ingestor import (
    ingest_accounts_csv,
    ingest_corporate_entities_csv,
    ingest_transactions_csv,
)
from backend.log_engine.ingestor import ingest_logs_stream
from backend.rag.service import ingest_documents_directory
from backend.schemas.investigation import InvestigationRunRequest
from backend.transaction_engine.analyzer import run_transaction_analysis


def seed_demo() -> dict:
    gen_dir = ROOT_DIR / "datasets" / "generated"
    docs_dir = ROOT_DIR / "datasets" / "documentation"

    fts5_ok = init_db()
    with SessionLocal() as db:
        ent = ingest_corporate_entities_csv(db, (gen_dir / "corporate_entities.csv").read_bytes())
        acct = ingest_accounts_csv(db, (gen_dir / "accounts.csv").read_bytes())
        tx = ingest_transactions_csv(db, (gen_dir / "transactions.csv").read_bytes())
        findings = run_transaction_analysis(db)
        log_j = ingest_logs_stream(db, (gen_dir / "app_logs.jsonl").read_bytes(), "app_logs.jsonl")
        log_t = ingest_logs_stream(db, (gen_dir / "app_logs.log").read_bytes(), "app_logs.log")
        docs = ingest_documents_directory(db, docs_dir)
        detected = detect_incidents_from_db(db)

        # Create 3 sample investigations if none exist yet so the UI opens with live reports.
        existing_inv_count = int(db.scalar(select(func.count(Investigation.investigation_id))) or 0)
        seeded_investigations: list[str] = []
        if existing_inv_count == 0:
            priority_targets = [
                ("CORP102", "legal_entity_mismatch"),
                (None, "database_timeout"),
                (None, "invalid_account_reference"),
            ]
            chosen: list[Incident] = []
            seen_ids: set[str] = set()
            for corp, cat in priority_targets:
                stmt = select(Incident).where(Incident.category == cat)
                if corp:
                    stmt = stmt.where(Incident.primary_corporate_id == corp)
                inc = db.scalar(stmt.limit(1))
                if inc is not None and inc.incident_id not in seen_ids:
                    chosen.append(inc)
                    seen_ids.add(inc.incident_id)

            for inc in chosen:
                report = run_investigation(
                    db=db,
                    request=InvestigationRunRequest(
                        incident_id=inc.incident_id,
                        query=inc.query,
                        corporate_id=inc.primary_corporate_id,
                        use_llm=False,
                        top_k_docs=3,
                    ),
                )
                seeded_investigations.append(report.investigation_id)

        return {
            "status": "ok",
            "fts5_available": fts5_ok,
            "entities_inserted": ent.ingestion_run.records_inserted,
            "accounts_inserted": acct.ingestion_run.records_inserted,
            "transactions_inserted": tx.ingestion_run.records_inserted,
            "tx_duplicates_skipped": tx.ingestion_run.duplicates_skipped,
            "total_findings": findings.total_findings,
            "logs_inserted": log_j.ingestion_run.records_inserted + log_t.ingestion_run.records_inserted,
            "docs_indexed": len(docs.documents_indexed),
            "docs_skipped_unchanged": docs.ingestion_run.duplicates_skipped,
            "incidents_created": detected.incidents_created,
            "incidents_existing_skipped": detected.incidents_skipped_existing,
            "sample_investigations_created": seeded_investigations,
        }


if __name__ == "__main__":
    print(json.dumps(seed_demo(), indent=2))
