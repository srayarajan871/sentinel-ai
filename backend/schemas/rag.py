"""Pydantic schemas for technical documents, chunks, RAG search, and retrieval evaluation."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.transaction import IngestionRunRead


SearchMode = Literal["fts", "semantic", "hybrid"]


class DocumentChunkRead(BaseModel):
    """Read schema for a single stored document chunk."""

    model_config = ConfigDict(from_attributes=True)

    chunk_id: str
    doc_id: str
    chunk_index: int
    content: str
    token_estimate: int
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentRead(BaseModel):
    """Read schema for document catalog entries."""

    model_config = ConfigDict(from_attributes=True)

    doc_id: str
    title: str
    doc_type: str
    service: str | None
    file_path: str
    content_hash: str
    chunk_count: int
    ingested_at: datetime


class DocumentDetail(DocumentRead):
    """Detailed document view including stored chunks."""

    chunks: list[DocumentChunkRead] = Field(default_factory=list)


class DocumentIngestionResponse(BaseModel):
    """Summary returned after ingesting one or more technical documents."""

    ingestion_run: IngestionRunRead
    documents_indexed: list[str] = Field(default_factory=list)
    total_chunks_created: int = 0
    errors: list[str] = Field(default_factory=list)


class SearchResultItem(BaseModel):
    """Attributed evidence chunk returned by FTS5, semantic, or hybrid search."""

    rank: int
    doc_id: str
    chunk_id: str
    title: str
    service: str | None = None
    doc_type: str | None = None
    score: float
    retrieval_method: str
    snippet: str
    content: str


class DocumentSearchResponse(BaseModel):
    """Search response containing attributed results and execution metadata."""

    query: str
    mode: SearchMode
    effective_mode: SearchMode
    top_k: int
    total_results: int
    latency_ms: float
    degraded_reason: str | None = None
    results: list[SearchResultItem] = Field(default_factory=list)


class EmbeddingIndexStatus(BaseModel):
    """Status of the lightweight NumPy vector index."""

    vector_backend: str = "numpy_cosine"
    embedding_backend: str = "onnx"
    embedding_model: str
    index_built: bool
    indexed_chunks: int = 0
    embedding_dim: int = 0
    index_size_kb: float = 0.0
    model_currently_loaded: bool = False


class RetrievalIndexBuildResponse(BaseModel):
    """Result summary after building the ONNX + NumPy vector index."""

    vector_backend: str
    embedding_model: str
    chunks_indexed: int
    embedding_dim: int
    build_time_ms: float
    model_unloaded_after: bool
    index_size_kb: float
    peak_rss_mb: float | None = None
