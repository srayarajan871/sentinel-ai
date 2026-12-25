"""CSV ingestion endpoints for reference data and transactions."""

import json

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.database.models import IngestionRun
from backend.database.session import get_db
from backend.ingestion.csv_ingestor import (
    ingest_accounts_csv,
    ingest_corporate_entities_csv,
    ingest_transactions_csv,
)
from backend.log_engine.ingestor import ingest_logs_stream
from backend.rag.service import ingest_single_document
from backend.schemas.common import PaginatedResponse
from backend.schemas.log import LogIngestionResponse
from backend.schemas.rag import DocumentIngestionResponse
from backend.schemas.transaction import IngestionRunRead, TransactionIngestionResponse
from backend.transaction_engine.analyzer import run_transaction_analysis


router = APIRouter(prefix="/ingest", tags=["ingestion"])


def _validate_csv_upload(file: UploadFile) -> str:
    filename = file.filename or "upload.csv"
    if not filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are accepted by this endpoint.",
        )
    return filename


def _validate_log_upload(file: UploadFile) -> str:
    filename = file.filename or "app_logs.jsonl"
    if not filename.lower().endswith((".jsonl", ".json", ".log", ".txt")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .jsonl, .json, .log, or .txt files are accepted by this endpoint.",
        )
    return filename


def _validate_doc_upload(file: UploadFile) -> str:
    filename = file.filename or "runbook.txt"
    if not filename.lower().endswith((".txt", ".md", ".pdf")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .txt, .md, or .pdf files are accepted by this endpoint.",
        )
    return filename


@router.post("/reference/entities", response_model=TransactionIngestionResponse)
def upload_corporate_entities(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> TransactionIngestionResponse:
    """Ingest corporate entity master records from CSV."""
    filename = _validate_csv_upload(file)
    try:
        return ingest_corporate_entities_csv(db, file.file, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/reference/accounts", response_model=TransactionIngestionResponse)
def upload_accounts(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> TransactionIngestionResponse:
    """Ingest corporate account master records from CSV."""
    filename = _validate_csv_upload(file)
    try:
        return ingest_accounts_csv(db, file.file, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/transactions", response_model=TransactionIngestionResponse)
def upload_transactions(
    file: UploadFile = File(...),
    auto_analyze: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> TransactionIngestionResponse:
    """Ingest transaction records from CSV with duplicate and malformed row tracking."""
    filename = _validate_csv_upload(file)
    try:
        result = ingest_transactions_csv(db, file.file, filename=filename)
        if auto_analyze and result.ingestion_run.records_inserted > 0:
            run_transaction_analysis(db=db)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/logs", response_model=LogIngestionResponse)
def upload_logs(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> LogIngestionResponse:
    """Ingest structured JSONL or plain-text application log files."""
    filename = _validate_log_upload(file)
    try:
        return ingest_logs_stream(db, file.file, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/documents", response_model=DocumentIngestionResponse)
def upload_document(
    file: UploadFile = File(...),
    doc_id: str | None = Query(default=None),
    title: str | None = Query(default=None),
    service: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> DocumentIngestionResponse:
    """Extract, clean, chunk, and index a TXT, MD, or PDF technical document into FTS5."""
    filename = _validate_doc_upload(file)
    try:
        data = file.file.read()
        return ingest_single_document(
            db=db,
            data=data,
            filename=filename,
            doc_id=doc_id,
            title=title,
            service=service,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/runs", response_model=PaginatedResponse[IngestionRunRead])
def list_ingestion_runs(
    source_type: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_size, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[IngestionRunRead]:
    """List persisted ingestion audit runs."""
    stmt = select(IngestionRun)
    count_stmt = select(func.count(IngestionRun.id))
    if source_type:
        stmt = stmt.where(IngestionRun.source_type == source_type)
        count_stmt = count_stmt.where(IngestionRun.source_type == source_type)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(desc(IngestionRun.created_at), desc(IngestionRun.id)).limit(limit).offset(offset)
    ).all()

    items = [
        IngestionRunRead(
            id=row.id,
            source_type=row.source_type,
            filename=row.filename,
            records_received=row.records_received,
            records_inserted=row.records_inserted,
            records_updated=row.records_updated,
            duplicates_skipped=row.duplicates_skipped,
            malformed_count=row.malformed_count,
            summary=json.loads(row.summary_json or "{}"),
            created_at=row.created_at,
        )
        for row in rows
    ]
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)
