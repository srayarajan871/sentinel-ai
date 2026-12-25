"""Log explorer, statistics, event grouping, and transaction correlation endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.database.models import LogEntry
from backend.database.session import get_db
from backend.log_engine.correlator import (
    correlate_by_identifier,
    get_log_stats,
    group_related_events,
    serialize_log,
)
from backend.schemas.common import PaginatedResponse
from backend.schemas.log import (
    LogEntryRead,
    LogGroupSummary,
    LogStatsResponse,
    TransactionLogCorrelationResponse,
)


router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("", response_model=PaginatedResponse[LogEntryRead])
def list_logs(
    level: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    service: str | None = Query(default=None),
    error_code: str | None = Query(default=None),
    correlation_id: str | None = Query(default=None),
    tx_id: str | None = Query(default=None),
    corporate_id: str | None = Query(default=None),
    raw_format: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_size, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[LogEntryRead]:
    """Return paginated application logs with optional filters."""
    stmt = select(LogEntry)
    count_stmt = select(func.count(LogEntry.id))

    if level:
        upper = level.upper()
        stmt = stmt.where(LogEntry.level == upper)
        count_stmt = count_stmt.where(LogEntry.level == upper)
    if classification:
        lower = classification.lower()
        stmt = stmt.where(LogEntry.classification == lower)
        count_stmt = count_stmt.where(LogEntry.classification == lower)
    if service:
        stmt = stmt.where(LogEntry.service == service)
        count_stmt = count_stmt.where(LogEntry.service == service)
    if error_code:
        stmt = stmt.where(LogEntry.error_code == error_code)
        count_stmt = count_stmt.where(LogEntry.error_code == error_code)
    if correlation_id:
        stmt = stmt.where(LogEntry.correlation_id == correlation_id)
        count_stmt = count_stmt.where(LogEntry.correlation_id == correlation_id)
    if tx_id:
        stmt = stmt.where(LogEntry.tx_id == tx_id)
        count_stmt = count_stmt.where(LogEntry.tx_id == tx_id)
    if corporate_id:
        stmt = stmt.where(LogEntry.corporate_id == corporate_id)
        count_stmt = count_stmt.where(LogEntry.corporate_id == corporate_id)
    if raw_format:
        lower_fmt = raw_format.lower()
        stmt = stmt.where(LogEntry.raw_format == lower_fmt)
        count_stmt = count_stmt.where(LogEntry.raw_format == lower_fmt)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(asc(LogEntry.log_timestamp), asc(LogEntry.id)).limit(limit).offset(offset)
    ).all()
    return PaginatedResponse(
        items=[serialize_log(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/stats", response_model=LogStatsResponse)
def log_stats(db: Session = Depends(get_db)) -> LogStatsResponse:
    """Return aggregated log counts by level, classification, service, error code, and format."""
    return get_log_stats(db)


@router.get("/groups", response_model=list[LogGroupSummary])
def log_groups(
    corporate_id: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    min_events: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[LogGroupSummary]:
    """Group related application log events by correlation ID."""
    return group_related_events(
        db=db,
        corporate_id=corporate_id,
        classification=classification,
        min_events=min_events,
        limit=limit,
    )


@router.get("/correlate/{identifier}", response_model=TransactionLogCorrelationResponse)
def correlate_logs(
    identifier: str,
    db: Session = Depends(get_db),
) -> TransactionLogCorrelationResponse:
    """Correlate a transaction ID or correlation ID against transactions, findings, and logs."""
    result = correlate_by_identifier(db, identifier)
    if not result.matched_transactions and not result.logs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No transaction or log records matched identifier '{identifier}'.",
        )
    return result
