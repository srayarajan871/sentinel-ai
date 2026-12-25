"""Knowledge base, document search, and vector index management API endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.database.models import Document, DocumentChunk
from backend.database.session import get_db
from backend.rag.service import build_vector_index, get_index_status, search_documents
from backend.schemas.common import PaginatedResponse
from backend.schemas.rag import (
    DocumentChunkRead,
    DocumentDetail,
    DocumentRead,
    DocumentSearchResponse,
    EmbeddingIndexStatus,
    RetrievalIndexBuildResponse,
    SearchMode,
)


router = APIRouter(prefix="/documents", tags=["knowledge-base"])


@router.get("", response_model=PaginatedResponse[DocumentRead])
def list_documents(
    service: str | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_size, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[DocumentRead]:
    """List ingested technical documents with pagination."""
    stmt = select(Document)
    count_stmt = select(func.count(Document.doc_id))
    if service:
        stmt = stmt.where(Document.service == service)
        count_stmt = count_stmt.where(Document.service == service)
    if doc_type:
        lower = doc_type.lower()
        stmt = stmt.where(Document.doc_type == lower)
        count_stmt = count_stmt.where(Document.doc_type == lower)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(stmt.order_by(asc(Document.doc_id)).limit(limit).offset(offset)).all()
    return PaginatedResponse(
        items=[DocumentRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/search", response_model=DocumentSearchResponse)
def search_knowledge_base(
    q: str = Query(min_length=1, max_length=500),
    mode: SearchMode = Query(default="fts"),
    top_k: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
) -> DocumentSearchResponse:
    """Search technical runbooks via FTS5, ONNX semantic search, or hybrid RRF."""
    try:
        return search_documents(db=db, query=q, mode=mode, top_k=top_k)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/index/status", response_model=EmbeddingIndexStatus)
def vector_index_status() -> EmbeddingIndexStatus:
    """Return status of the lightweight NumPy cosine vector index."""
    return get_index_status()


@router.post("/index/build", response_model=RetrievalIndexBuildResponse)
def rebuild_vector_index(
    batch_size: int = Query(default=16, ge=1, le=64),
    db: Session = Depends(get_db),
) -> RetrievalIndexBuildResponse:
    """Build or refresh the ONNX all-MiniLM-L6-v2 NumPy vector index."""
    try:
        return build_vector_index(db=db, batch_size=batch_size)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(
    doc_id: str,
    db: Session = Depends(get_db),
) -> DocumentDetail:
    """Retrieve a single document along with its indexed chunks."""
    doc = db.get(Document, doc_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{doc_id}' not found.",
        )

    chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.doc_id == doc_id)
        .order_by(asc(DocumentChunk.chunk_index))
    ).all()
    base = DocumentRead.model_validate(doc).model_dump()
    return DocumentDetail(
        **base,
        chunks=[
            DocumentChunkRead(
                chunk_id=c.chunk_id,
                doc_id=c.doc_id,
                chunk_index=c.chunk_index,
                content=c.content,
                token_estimate=c.token_estimate,
                metadata=json.loads(c.metadata_json or "{}"),
            )
            for c in chunks
        ],
    )
