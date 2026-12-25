"""Runner executing deterministic transaction rules against SQLite records."""

from collections import Counter
import json
import time

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.database.models import Account, CorporateEntity, Transaction, TransactionFinding
from backend.schemas.transaction import TransactionAnalysisSummary
from backend.transaction_engine.rules import evaluate_transaction


def run_transaction_analysis(
    db: Session,
    corporate_id: str | None = None,
    tx_ids: list[str] | None = None,
    batch_size: int = 250,
) -> TransactionAnalysisSummary:
    """Run deterministic validation rules and persist findings in SQLite.

    Preserves ingestion-time findings (e.g., DUPLICATE_TRANSACTION_ID) so
    re-running analysis never erases duplicate detection history.
    """
    started = time.perf_counter()

    # Load compact reference tables once per run.
    entities = {
        row.corporate_id: row
        for row in db.scalars(select(CorporateEntity)).all()
    }
    accounts = {
        row.account_id: row
        for row in db.scalars(select(Account)).all()
    }

    # Build transaction scope filter.
    tx_stmt = select(Transaction).order_by(Transaction.id.asc())
    del_stmt = delete(TransactionFinding).where(TransactionFinding.source == "rule_engine")

    if corporate_id:
        tx_stmt = tx_stmt.where(Transaction.corporate_id == corporate_id)
        del_stmt = del_stmt.where(TransactionFinding.corporate_id == corporate_id)
    if tx_ids:
        tx_stmt = tx_stmt.where(Transaction.tx_id.in_(tx_ids))
        del_stmt = del_stmt.where(TransactionFinding.tx_id.in_(tx_ids))

    db.execute(del_stmt)

    # Stream transactions in bounded batches for low memory footprint.
    tx_count = 0
    rule_finding_count = 0
    offset = 0
    while True:
        batch = db.scalars(tx_stmt.limit(batch_size).offset(offset)).all()
        if not batch:
            break

        to_insert: list[TransactionFinding] = []
        for tx in batch:
            tx_count += 1
            for finding in evaluate_transaction(tx, entities, accounts):
                to_insert.append(
                    TransactionFinding(
                        tx_id=finding.tx_id,
                        corporate_id=finding.corporate_id,
                        rule_code=finding.rule_code,
                        category=finding.category,
                        severity=finding.severity,
                        message=finding.message,
                        details_json=json.dumps(finding.details),
                        source="rule_engine",
                    )
                )
        if to_insert:
            db.add_all(to_insert)
            rule_finding_count += len(to_insert)
        offset += len(batch)

    db.commit()

    # Summarize all findings within the requested scope (including preserved ingestion duplicates).
    summary_stmt = select(
        TransactionFinding.tx_id,
        TransactionFinding.rule_code,
        TransactionFinding.category,
        TransactionFinding.severity,
        TransactionFinding.source,
    )
    if corporate_id:
        summary_stmt = summary_stmt.where(TransactionFinding.corporate_id == corporate_id)
    if tx_ids:
        summary_stmt = summary_stmt.where(TransactionFinding.tx_id.in_(tx_ids))

    rows = db.execute(summary_stmt).all()
    by_rule = Counter(r.rule_code for r in rows)
    by_category = Counter(r.category for r in rows)
    by_severity = Counter(r.severity for r in rows)
    preserved = sum(1 for r in rows if r.source != "rule_engine")
    affected_txs = len({r.tx_id for r in rows})

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    return TransactionAnalysisSummary(
        transactions_analyzed=tx_count,
        transactions_with_findings=affected_txs,
        total_findings=len(rows),
        rule_engine_findings=rule_finding_count,
        preserved_ingestion_findings=preserved,
        by_rule_code=dict(sorted(by_rule.items())),
        by_category=dict(sorted(by_category.items())),
        by_severity=dict(sorted(by_severity.items())),
        duration_ms=duration_ms,
    )


def get_total_findings_count(db: Session) -> int:
    """Return total stored transaction findings count."""
    return int(db.scalar(select(func.count(TransactionFinding.id))) or 0)
