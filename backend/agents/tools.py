"""Explicit typed tools invoked by Agent 2 (Evidence Investigation Agent)."""

from __future__ import annotations

from collections import Counter
import time

from sqlalchemy import asc, or_, select
from sqlalchemy.orm import Session

from backend.database.models import LogEntry, Transaction, TransactionFinding
from backend.rag.service import search_documents
from backend.schemas.investigation import (
    DocEvidenceItem,
    LogEvidenceItem,
    ToolCallTrace,
    TransactionEvidenceItem,
)


def tool_query_transactions(
    db: Session,
    corporate_ids: list[str] | None = None,
    tx_ids: list[str] | None = None,
    correlation_ids: list[str] | None = None,
    include_only_anomalies: bool = True,
    max_rows: int = 15,
) -> tuple[list[Transaction], int, ToolCallTrace]:
    """Query scoped transactions from SQLite with anomaly prioritization."""
    t0 = time.perf_counter()
    stmt = select(Transaction)
    filters = []
    if tx_ids:
        filters.append(Transaction.tx_id.in_(tx_ids))
    if correlation_ids:
        filters.append(Transaction.correlation_id.in_(correlation_ids))
    if corporate_ids and not tx_ids:
        filters.append(Transaction.corporate_id.in_(corporate_ids))

    if filters:
        stmt = stmt.where(or_(*filters))

    rows = db.scalars(stmt.order_by(asc(Transaction.tx_timestamp), asc(Transaction.id))).all()

    if include_only_anomalies and not tx_ids:
        anomalous = [
            r for r in rows
            if (r.status or "").upper() in {"FAILED", "ERROR", "TIMEOUT", "REJECTED", "DECLINED"}
            or (r.error_code and r.error_code.strip())
            or not r.account_id
            or not r.legal_entity_code
            or not r.currency
        ]
        # Fall back to all rows in scope if none looked overtly anomalous (e.g. duplicates).
        selected = anomalous if anomalous else rows
    else:
        selected = rows

    elapsed = round((time.perf_counter() - t0) * 1000, 2)
    trace = ToolCallTrace(
        tool_name="query_transactions",
        arguments={
            "corporate_ids": corporate_ids or [],
            "tx_ids_count": len(tx_ids or []),
            "correlation_ids_count": len(correlation_ids or []),
            "include_only_anomalies": include_only_anomalies,
        },
        result_count=len(selected),
        duration_ms=elapsed,
    )
    return selected[:max_rows], len(selected), trace


def tool_query_findings(
    db: Session,
    tx_ids: list[str],
) -> tuple[list[TransactionFinding], dict[str, int], dict[str, int], ToolCallTrace]:
    """Fetch deterministic rule findings attached to scoped transactions."""
    t0 = time.perf_counter()
    if not tx_ids:
        return [], {}, {}, ToolCallTrace(tool_name="query_transaction_findings", arguments={"tx_ids_count": 0}, result_count=0, duration_ms=0.0)

    findings = db.scalars(
        select(TransactionFinding)
        .where(TransactionFinding.tx_id.in_(tx_ids))
        .order_by(asc(TransactionFinding.id))
    ).all()
    by_rule = dict(sorted(Counter(f.rule_code for f in findings).items()))
    by_cat = dict(sorted(Counter(f.category for f in findings).items()))
    elapsed = round((time.perf_counter() - t0) * 1000, 2)
    trace = ToolCallTrace(
        tool_name="query_transaction_findings",
        arguments={"tx_ids_count": len(tx_ids)},
        result_count=len(findings),
        duration_ms=elapsed,
    )
    return findings, by_rule, by_cat, trace


def tool_correlate_logs(
    db: Session,
    tx_ids: list[str],
    correlation_ids: list[str],
    corporate_ids: list[str] | None = None,
    max_rows: int = 20,
) -> tuple[list[LogEvidenceItem], int, dict[str, int], ToolCallTrace]:
    """Correlate error/warning/context logs matching tx_id or correlation_id."""
    t0 = time.perf_counter()
    clauses = []
    if tx_ids:
        clauses.append(LogEntry.tx_id.in_(tx_ids))
    if correlation_ids:
        clauses.append(LogEntry.correlation_id.in_(correlation_ids))

    if not clauses and corporate_ids:
        clauses.append(
            (LogEntry.corporate_id.in_(corporate_ids))
            & (LogEntry.classification.in_(("error", "warning")))
        )

    if not clauses:
        return [], 0, {}, ToolCallTrace(tool_name="correlate_logs", arguments={}, result_count=0, duration_ms=0.0)

    rows = db.scalars(
        select(LogEntry)
        .where(or_(*clauses))
        .order_by(asc(LogEntry.log_timestamp), asc(LogEntry.id))
    ).all()

    # Prioritize error & warning logs first when truncating to bounded evidence size.
    prioritized = sorted(
        rows,
        key=lambda l: (0 if l.classification == "error" else (1 if l.classification == "warning" else 2), l.id),
    )
    err_counts = dict(sorted(Counter(l.error_code for l in rows if l.error_code).items()))
    items = [
        LogEvidenceItem(
            log_ref_id=l.log_ref_id,
            log_timestamp=l.log_timestamp,
            level=l.level,
            service=l.service,
            correlation_id=l.correlation_id,
            tx_id=l.tx_id,
            error_code=l.error_code,
            message=l.message,
        )
        for l in prioritized[:max_rows]
    ]
    elapsed = round((time.perf_counter() - t0) * 1000, 2)
    trace = ToolCallTrace(
        tool_name="correlate_logs",
        arguments={
            "tx_ids_count": len(tx_ids),
            "correlation_ids_count": len(correlation_ids),
        },
        result_count=len(rows),
        duration_ms=elapsed,
    )
    return items, len(rows), err_counts, trace


def tool_search_docs_fts5(
    db: Session,
    query: str,
    top_k: int = 3,
) -> tuple[list[DocEvidenceItem], ToolCallTrace]:
    """Retrieve technical runbooks using the verified SQLite FTS5 baseline."""
    t0 = time.perf_counter()
    resp = search_documents(db=db, query=query, mode="fts", top_k=top_k)
    items = [
        DocEvidenceItem(
            doc_id=r.doc_id,
            chunk_id=r.chunk_id,
            title=r.title,
            service=r.service,
            score=r.score,
            retrieval_method=r.retrieval_method,
            snippet=r.snippet,
        )
        for r in resp.results
    ]
    elapsed = round((time.perf_counter() - t0) * 1000, 2)
    trace = ToolCallTrace(
        tool_name="search_documentation_fts5",
        arguments={"query": query[:120], "top_k": top_k},
        result_count=len(items),
        duration_ms=elapsed,
    )
    return items, trace


def build_transaction_evidence(
    tx_rows: list[Transaction],
    findings: list[TransactionFinding],
) -> list[TransactionEvidenceItem]:
    """Attach deterministic finding summaries onto transaction evidence items."""
    by_tx: dict[str, list[TransactionFinding]] = {}
    for f in findings:
        by_tx.setdefault(f.tx_id, []).append(f)

    items: list[TransactionEvidenceItem] = []
    for tx in tx_rows:
        tx_findings = by_tx.get(tx.tx_id, [])
        items.append(
            TransactionEvidenceItem(
                tx_id=tx.tx_id,
                corporate_id=tx.corporate_id,
                legal_entity_code=tx.legal_entity_code,
                account_id=tx.account_id,
                amount=tx.amount,
                currency=tx.currency,
                status=tx.status,
                error_code=tx.error_code,
                correlation_id=tx.correlation_id,
                downstream_service=tx.downstream_service,
                finding_codes=sorted({f.rule_code for f in tx_findings}),
                finding_messages=[f.message for f in tx_findings[:4]],
            )
        )
    return items
