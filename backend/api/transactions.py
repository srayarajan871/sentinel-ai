"""Transaction explorer and deterministic rule analysis endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.database.models import Transaction, TransactionFinding
from backend.database.session import get_db
from backend.schemas.common import PaginatedResponse
from backend.schemas.transaction import (
    TransactionAnalysisRequest,
    TransactionAnalysisSummary,
    TransactionDetail,
    TransactionFindingRead,
    TransactionRead,
)
from backend.transaction_engine.analyzer import run_transaction_analysis


router = APIRouter(prefix="/transactions", tags=["transactions"])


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


@router.get("", response_model=PaginatedResponse[TransactionRead])
def list_transactions(
    corporate_id: str | None = Query(default=None),
    legal_entity_code: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    tx_status: str | None = Query(default=None, alias="status"),
    error_code: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_size, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TransactionRead]:
    """Return paginated transactions with optional filters."""
    stmt = select(Transaction)
    count_stmt = select(func.count(Transaction.id))

    if corporate_id:
        stmt = stmt.where(Transaction.corporate_id == corporate_id)
        count_stmt = count_stmt.where(Transaction.corporate_id == corporate_id)
    if legal_entity_code:
        stmt = stmt.where(Transaction.legal_entity_code == legal_entity_code)
        count_stmt = count_stmt.where(Transaction.legal_entity_code == legal_entity_code)
    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)
        count_stmt = count_stmt.where(Transaction.account_id == account_id)
    if tx_status:
        upper_status = tx_status.upper()
        stmt = stmt.where(Transaction.status == upper_status)
        count_stmt = count_stmt.where(Transaction.status == upper_status)
    if error_code:
        stmt = stmt.where(Transaction.error_code == error_code)
        count_stmt = count_stmt.where(Transaction.error_code == error_code)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(stmt.order_by(Transaction.id.asc()).limit(limit).offset(offset)).all()
    return PaginatedResponse(
        items=[TransactionRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/analyze", response_model=TransactionAnalysisSummary)
def analyze_transactions(
    request: TransactionAnalysisRequest | None = None,
    db: Session = Depends(get_db),
) -> TransactionAnalysisSummary:
    """Run deterministic transaction validation rules across stored transactions."""
    req = request or TransactionAnalysisRequest()
    return run_transaction_analysis(
        db=db,
        corporate_id=req.corporate_id,
        tx_ids=req.tx_ids,
    )


@router.get("/findings", response_model=PaginatedResponse[TransactionFindingRead])
def list_findings(
    corporate_id: str | None = Query(default=None),
    tx_id: str | None = Query(default=None),
    rule_code: str | None = Query(default=None),
    category: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_size, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TransactionFindingRead]:
    """Return paginated deterministic validation findings."""
    stmt = select(TransactionFinding)
    count_stmt = select(func.count(TransactionFinding.id))

    if corporate_id:
        stmt = stmt.where(TransactionFinding.corporate_id == corporate_id)
        count_stmt = count_stmt.where(TransactionFinding.corporate_id == corporate_id)
    if tx_id:
        stmt = stmt.where(TransactionFinding.tx_id == tx_id)
        count_stmt = count_stmt.where(TransactionFinding.tx_id == tx_id)
    if rule_code:
        stmt = stmt.where(TransactionFinding.rule_code == rule_code)
        count_stmt = count_stmt.where(TransactionFinding.rule_code == rule_code)
    if category:
        stmt = stmt.where(TransactionFinding.category == category)
        count_stmt = count_stmt.where(TransactionFinding.category == category)
    if severity:
        upper_sev = severity.upper()
        stmt = stmt.where(TransactionFinding.severity == upper_sev)
        count_stmt = count_stmt.where(TransactionFinding.severity == upper_sev)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(desc(TransactionFinding.id)).limit(limit).offset(offset)
    ).all()
    return PaginatedResponse(
        items=[_serialize_finding(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{tx_id}", response_model=TransactionDetail)
def get_transaction(
    tx_id: str,
    db: Session = Depends(get_db),
) -> TransactionDetail:
    """Return a single transaction along with its deterministic findings."""
    tx = db.scalar(select(Transaction).where(Transaction.tx_id == tx_id))
    if tx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction '{tx_id}' not found.",
        )

    findings = db.scalars(
        select(TransactionFinding)
        .where(TransactionFinding.tx_id == tx_id)
        .order_by(TransactionFinding.id.asc())
    ).all()

    base = TransactionRead.model_validate(tx).model_dump()
    return TransactionDetail(
        **base,
        payload=json.loads(tx.payload_json or "{}"),
        findings=[_serialize_finding(f) for f in findings],
    )
