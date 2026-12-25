"""Log aggregation, event grouping, and transaction-to-log correlation."""

from collections import Counter, defaultdict
import json

from sqlalchemy import asc, func, or_, select
from sqlalchemy.orm import Session

from backend.database.models import LogEntry, Transaction, TransactionFinding
from backend.schemas.log import (
    CorrelationMatchSummary,
    LogEntryRead,
    LogGroupSummary,
    LogStatsResponse,
    TransactionLogCorrelationResponse,
)
from backend.schemas.transaction import TransactionFindingRead, TransactionRead


def serialize_log(row: LogEntry) -> LogEntryRead:
    """Convert ORM LogEntry into Pydantic LogEntryRead."""
    return LogEntryRead(
        id=row.id,
        log_ref_id=row.log_ref_id,
        log_timestamp=row.log_timestamp,
        level=row.level,
        classification=row.classification,
        service=row.service,
        correlation_id=row.correlation_id,
        tx_id=row.tx_id,
        corporate_id=row.corporate_id,
        error_code=row.error_code,
        message=row.message,
        raw_format=row.raw_format,
        metadata=json.loads(row.metadata_json or "{}"),
        source_line_number=row.source_line_number,
        ingestion_run_id=row.ingestion_run_id,
    )


def _serialize_finding(row: TransactionFinding) -> TransactionFindingRead:
    return TransactionFindingRead(
        id=row.id,
        tx_id=row.tx_id,
        corporate_id=row.corporate_id,
        rule_code=row.rule_code,
        category=row.category,
        severity=row.severity,  # type: ignore[arg-type]
        message=row.message,
        details=json.loads(row.details_json or "{}"),
        source=row.source,
        ingestion_run_id=row.ingestion_run_id,
        detected_at=row.detected_at,
    )


def get_log_stats(db: Session) -> LogStatsResponse:
    """Compute aggregated log counts by severity, classification, service, error code, and format."""
    total = int(db.scalar(select(func.count(LogEntry.id))) or 0)

    def _grouped(col) -> dict[str, int]:
        rows = db.execute(
            select(col, func.count(LogEntry.id)).where(col.is_not(None)).group_by(col)
        ).all()
        return dict(sorted((str(k), int(v)) for k, v in rows))

    return LogStatsResponse(
        total_logs=total,
        by_level=_grouped(LogEntry.level),
        by_classification=_grouped(LogEntry.classification),
        by_service=_grouped(LogEntry.service),
        by_error_code=_grouped(LogEntry.error_code),
        by_format=_grouped(LogEntry.raw_format),
    )


def group_related_events(
    db: Session,
    corporate_id: str | None = None,
    classification: str | None = None,
    min_events: int = 1,
    limit: int = 50,
) -> list[LogGroupSummary]:
    """Group related log events by correlation_id, prioritized by error volume."""
    stmt = select(LogEntry).where(LogEntry.correlation_id.is_not(None))
    if corporate_id:
        stmt = stmt.where(LogEntry.corporate_id == corporate_id)
    if classification:
        stmt = stmt.where(LogEntry.classification == classification.lower())

    rows = db.scalars(stmt.order_by(asc(LogEntry.log_timestamp), asc(LogEntry.id))).all()
    grouped: dict[str, list[LogEntry]] = defaultdict(list)
    for row in rows:
        if row.correlation_id:
            grouped[row.correlation_id].append(row)

    summaries: list[LogGroupSummary] = []
    for corr_id, events in grouped.items():
        if len(events) < min_events:
            continue
        timestamps = [e.log_timestamp for e in events if e.log_timestamp is not None]
        summaries.append(
            LogGroupSummary(
                correlation_id=corr_id,
                event_count=len(events),
                error_count=sum(1 for e in events if e.classification == "error"),
                warning_count=sum(1 for e in events if e.classification == "warning"),
                services=sorted({e.service for e in events if e.service}),
                error_codes=sorted({e.error_code for e in events if e.error_code}),
                tx_ids=sorted({e.tx_id for e in events if e.tx_id}),
                corporate_ids=sorted({e.corporate_id for e in events if e.corporate_id}),
                first_seen=min(timestamps) if timestamps else None,
                last_seen=max(timestamps) if timestamps else None,
            )
        )

    summaries.sort(key=lambda g: (-g.error_count, -g.event_count, g.correlation_id))
    return summaries[:limit]


def correlate_by_identifier(
    db: Session,
    identifier: str,
) -> TransactionLogCorrelationResponse:
    """Correlate transactions, rule findings, and application logs via tx_id or correlation_id."""
    key = identifier.strip()

    # 1. Resolve matching transactions by either tx_id or correlation_id.
    matched_txs = db.scalars(
        select(Transaction)
        .where(or_(Transaction.tx_id == key, Transaction.correlation_id == key))
        .order_by(asc(Transaction.tx_timestamp), asc(Transaction.id))
    ).all()

    tx_ids = {t.tx_id for t in matched_txs}
    corr_ids = {t.correlation_id for t in matched_txs if t.correlation_id}

    # Include the input identifier directly so orphan logs without DB transactions still resolve.
    if key.startswith("TX-"):
        tx_ids.add(key)
    else:
        corr_ids.add(key)

    # 2. Fetch directly matched logs first to discover any additional correlation_ids.
    clauses = []
    if tx_ids:
        clauses.append(LogEntry.tx_id.in_(tx_ids))
    if corr_ids:
        clauses.append(LogEntry.correlation_id.in_(corr_ids))

    initial_logs = db.scalars(
        select(LogEntry).where(or_(*clauses)).order_by(asc(LogEntry.log_timestamp), asc(LogEntry.id))
    ).all() if clauses else []

    discovered_corrs = {l.correlation_id for l in initial_logs if l.correlation_id}
    all_corrs = corr_ids | discovered_corrs

    # 3. Expand across any sibling logs sharing discovered correlation IDs.
    if discovered_corrs - corr_ids:
        expand_clauses = []
        if tx_ids:
            expand_clauses.append(LogEntry.tx_id.in_(tx_ids))
        if all_corrs:
            expand_clauses.append(LogEntry.correlation_id.in_(all_corrs))
        all_logs = db.scalars(
            select(LogEntry)
            .where(or_(*expand_clauses))
            .order_by(asc(LogEntry.log_timestamp), asc(LogEntry.id))
        ).all()
    else:
        all_logs = initial_logs

    # 4. Also resolve any transactions linked via discovered correlation IDs.
    if discovered_corrs - corr_ids:
        extra_txs = db.scalars(
            select(Transaction)
            .where(Transaction.correlation_id.in_(discovered_corrs - corr_ids))
            .order_by(asc(Transaction.tx_timestamp), asc(Transaction.id))
        ).all()
        seen_tx_pk = {t.id for t in matched_txs}
        matched_txs = list(matched_txs) + [t for t in extra_txs if t.id not in seen_tx_pk]
        tx_ids.update(t.tx_id for t in extra_txs)

    # 5. Fetch deterministic transaction findings.
    findings = (
        db.scalars(
            select(TransactionFinding)
            .where(TransactionFinding.tx_id.in_(tx_ids))
            .order_by(asc(TransactionFinding.id))
        ).all()
        if tx_ids
        else []
    )

    direct_tx_matches = sum(1 for l in all_logs if l.tx_id and l.tx_id in tx_ids)
    corr_matches = sum(1 for l in all_logs if l.correlation_id and l.correlation_id in all_corrs)
    timestamps = [l.log_timestamp for l in all_logs if l.log_timestamp is not None]

    # Count distinct levels/services cleanly.
    cls_counts = Counter(l.classification for l in all_logs)
    summary = CorrelationMatchSummary(
        total_logs_matched=len(all_logs),
        direct_tx_id_matches=direct_tx_matches,
        correlation_id_matches=corr_matches,
        error_count=cls_counts.get("error", 0),
        warning_count=cls_counts.get("warning", 0),
        services_involved=sorted({l.service for l in all_logs if l.service}),
        error_codes_observed=sorted({l.error_code for l in all_logs if l.error_code}),
        first_event_at=min(timestamps) if timestamps else None,
        last_event_at=max(timestamps) if timestamps else None,
    )

    return TransactionLogCorrelationResponse(
        identifier=key,
        matched_transactions=[TransactionRead.model_validate(t) for t in matched_txs],
        transaction_findings=[_serialize_finding(f) for f in findings],
        correlated_correlation_ids=sorted(all_corrs),
        logs=[serialize_log(l) for l in all_logs],
        summary=summary,
    )
