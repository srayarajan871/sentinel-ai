"""Document ingestion, FTS5 sync, vector indexing, and hybrid search orchestration."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from backend.core.config import BASE_DIR, get_settings
from backend.core.resource_monitor import capture_memory_snapshot
from backend.database.models import Document, DocumentChunk, IngestionRun
from backend.rag.chunker import chunk_text
from backend.rag.embedder import OnnxMiniLMEmbedder, TextEmbedder
from backend.rag.extractor import extract_text_from_bytes, extract_text_from_file
from backend.rag.fts_retriever import search_fts5
from backend.rag.vector_store import (
    get_index_metadata,
    index_exists,
    save_numpy_index,
    search_numpy_index,
)
from backend.schemas.rag import (
    DocumentIngestionResponse,
    DocumentSearchResponse,
    EmbeddingIndexStatus,
    RetrievalIndexBuildResponse,
    SearchMode,
    SearchResultItem,
)
from backend.schemas.transaction import IngestionRunRead


DEFAULT_INDEX_DIR = BASE_DIR / "datasets" / "rag_index"
_SHARED_EMBEDDER: OnnxMiniLMEmbedder | None = None


def get_default_embedder() -> OnnxMiniLMEmbedder:
    """Return lazily created singleton ONNX embedder instance."""
    global _SHARED_EMBEDDER
    if _SHARED_EMBEDDER is None:
        settings = get_settings()
        _SHARED_EMBEDDER = OnnxMiniLMEmbedder(model_name=settings.embedding_model)
    return _SHARED_EMBEDDER


def _make_snippet(content: str, max_chars: int = 240) -> str:
    if len(content) <= max_chars:
        return content
    return content[: max_chars - 3].rstrip() + "..."


def _serialize_run(run: IngestionRun) -> IngestionRunRead:
    return IngestionRunRead(
        id=run.id,
        source_type=run.source_type,
        filename=run.filename,
        records_received=run.records_received,
        records_inserted=run.records_inserted,
        records_updated=run.records_updated,
        duplicates_skipped=run.duplicates_skipped,
        malformed_count=run.malformed_count,
        summary=json.loads(run.summary_json or "{}"),
        created_at=run.created_at,
    )


def _upsert_document_record(
    db: Session,
    doc_id: str,
    title: str,
    service: str | None,
    file_path: str,
    cleaned_text: str,
    doc_type: str,
    chunk_size_words: int = 160,
    overlap_words: int = 30,
) -> tuple[str, int]:
    """Insert or update a document, its chunks, and SQLite FTS5 rows.

    Returns (action: 'inserted'|'updated'|'skipped', chunk_count).
    """
    content_hash = hashlib.sha256(cleaned_text.encode("utf-8")).hexdigest()
    existing = db.get(Document, doc_id)
    if existing is not None and existing.content_hash == content_hash:
        return "skipped", existing.chunk_count

    chunks = chunk_text(cleaned_text, chunk_size_words=chunk_size_words, overlap_words=overlap_words)

    if existing is None:
        doc = Document(
            doc_id=doc_id,
            title=title,
            doc_type=doc_type,
            service=service,
            file_path=file_path,
            content_hash=content_hash,
            chunk_count=len(chunks),
        )
        db.add(doc)
        action = "inserted"
    else:
        existing.title = title
        existing.doc_type = doc_type
        existing.service = service
        existing.file_path = file_path
        existing.content_hash = content_hash
        existing.chunk_count = len(chunks)
        db.execute(delete(DocumentChunk).where(DocumentChunk.doc_id == doc_id))
        db.execute(text("DELETE FROM document_chunks_fts WHERE doc_id = :doc_id"), {"doc_id": doc_id})
        action = "updated"

    for ch in chunks:
        chunk_id = f"{doc_id}-C{ch.chunk_index:03d}"
        db.add(
            DocumentChunk(
                chunk_id=chunk_id,
                doc_id=doc_id,
                chunk_index=ch.chunk_index,
                content=ch.content,
                token_estimate=ch.token_estimate,
                metadata_json=json.dumps({"service": service, "doc_type": doc_type, "title": title}),
            )
        )
        db.execute(
            text(
                "INSERT INTO document_chunks_fts (chunk_id, doc_id, title, content) "
                "VALUES (:chunk_id, :doc_id, :title, :content)"
            ),
            {"chunk_id": chunk_id, "doc_id": doc_id, "title": title, "content": ch.content},
        )

    return action, len(chunks)


def ingest_single_document(
    db: Session,
    data: bytes,
    filename: str,
    doc_id: str | None = None,
    title: str | None = None,
    service: str | None = None,
) -> DocumentIngestionResponse:
    """Extract, clean, chunk, and index a single TXT, MD, or PDF document."""
    cleaned_text, doc_type = extract_text_from_bytes(data, filename)
    if not cleaned_text:
        raise ValueError(f"Document '{filename}' contains no extractable text.")

    stem = Path(filename).stem
    resolved_doc_id = (doc_id or stem.upper().replace(" ", "_"))[:64]
    resolved_title = (title or stem.replace("_", " ").replace("-", " ").title())[:255]

    action, chunk_count = _upsert_document_record(
        db=db,
        doc_id=resolved_doc_id,
        title=resolved_title,
        service=service,
        file_path=filename,
        cleaned_text=cleaned_text,
        doc_type=doc_type,
    )

    run = IngestionRun(
        source_type="documents",
        filename=filename,
        records_received=1,
        records_inserted=1 if action == "inserted" else 0,
        records_updated=1 if action == "updated" else 0,
        duplicates_skipped=1 if action == "skipped" else 0,
        malformed_count=0,
        summary_json=json.dumps({"doc_id": resolved_doc_id, "chunks": chunk_count, "action": action}),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    return DocumentIngestionResponse(
        ingestion_run=_serialize_run(run),
        documents_indexed=[resolved_doc_id] if action != "skipped" else [],
        total_chunks_created=chunk_count if action != "skipped" else 0,
    )


def ingest_documents_directory(
    db: Session,
    docs_dir: Path,
) -> DocumentIngestionResponse:
    """Batch-ingest technical documents using catalog.json if present."""
    if not docs_dir.exists():
        raise ValueError(f"Documentation directory not found: {docs_dir}")

    catalog_path = docs_dir / "catalog.json"
    items: list[dict[str, str | None]] = []
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        items = catalog.get("documents", [])
    else:
        for file_path in sorted(docs_dir.iterdir()):
            if file_path.suffix.lower() in (".txt", ".md", ".pdf"):
                items.append(
                    {
                        "doc_id": file_path.stem.upper(),
                        "title": file_path.stem.replace("_", " ").replace("-", " ").title(),
                        "service": None,
                        "filename": file_path.name,
                    }
                )

    inserted = updated = skipped = malformed = total_chunks = 0
    indexed_ids: list[str] = []
    errors: list[str] = []

    for entry in items:
        fname = str(entry["filename"])
        fpath = docs_dir / fname
        try:
            cleaned_text, doc_type = extract_text_from_file(fpath)
            if not cleaned_text:
                raise ValueError("No extractable text.")
            action, c_count = _upsert_document_record(
                db=db,
                doc_id=str(entry["doc_id"]),
                title=str(entry["title"]),
                service=entry.get("service"),
                file_path=fname,
                cleaned_text=cleaned_text,
                doc_type=doc_type,
            )
            if action == "inserted":
                inserted += 1
                total_chunks += c_count
                indexed_ids.append(str(entry["doc_id"]))
            elif action == "updated":
                updated += 1
                total_chunks += c_count
                indexed_ids.append(str(entry["doc_id"]))
            else:
                skipped += 1
        except Exception as exc:
            malformed += 1
            errors.append(f"{fname}: {exc}")

    run = IngestionRun(
        source_type="documents",
        filename=docs_dir.name,
        records_received=len(items),
        records_inserted=inserted,
        records_updated=updated,
        duplicates_skipped=skipped,
        malformed_count=malformed,
        summary_json=json.dumps({"total_chunks_created": total_chunks, "errors": errors[:20]}),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    return DocumentIngestionResponse(
        ingestion_run=_serialize_run(run),
        documents_indexed=indexed_ids,
        total_chunks_created=total_chunks,
        errors=errors,
    )


def get_index_status(
    index_dir: Path | None = None,
    embedder: TextEmbedder | None = None,
) -> EmbeddingIndexStatus:
    """Return metadata status of the NumPy vector index without loading model weights."""
    settings = get_settings()
    active_dir = index_dir or DEFAULT_INDEX_DIR
    meta = get_index_metadata(active_dir)
    loaded = embedder.is_loaded if embedder is not None else (_SHARED_EMBEDDER.is_loaded if _SHARED_EMBEDDER else False)

    return EmbeddingIndexStatus(
        vector_backend="numpy_cosine",
        embedding_backend=settings.embedding_backend,
        embedding_model=embedder.model_name if embedder else settings.embedding_model,
        index_built=meta is not None,
        indexed_chunks=meta.indexed_chunks if meta else 0,
        embedding_dim=meta.embedding_dim if meta else 0,
        index_size_kb=meta.index_size_kb if meta else 0.0,
        model_currently_loaded=loaded,
    )


def build_vector_index(
    db: Session,
    embedder: TextEmbedder | None = None,
    index_dir: Path | None = None,
    batch_size: int = 16,
    unload_after: bool | None = None,
) -> RetrievalIndexBuildResponse:
    """Encode stored document chunks with ONNX all-MiniLM-L6-v2 and save NumPy index."""
    settings = get_settings()
    active_embedder = embedder or get_default_embedder()
    active_dir = index_dir or DEFAULT_INDEX_DIR
    should_unload = settings.low_memory_mode if unload_after is None else unload_after

    started = time.perf_counter()
    rows = db.execute(
        select(DocumentChunk.chunk_id, DocumentChunk.doc_id, Document.title, DocumentChunk.content)
        .join(Document, Document.doc_id == DocumentChunk.doc_id)
        .order_by(DocumentChunk.doc_id.asc(), DocumentChunk.chunk_index.asc())
    ).all()

    if not rows:
        raise ValueError("No document chunks available to index. Ingest documents first.")

    chunk_ids = [r.chunk_id for r in rows]
    doc_ids = [r.doc_id for r in rows]
    texts = [f"{r.title}\n{r.content}" for r in rows]

    vectors = active_embedder.embed(texts, batch_size=batch_size)
    meta = save_numpy_index(active_dir, chunk_ids, doc_ids, vectors)
    mem_snap = capture_memory_snapshot()

    if should_unload:
        active_embedder.unload()

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    return RetrievalIndexBuildResponse(
        vector_backend="numpy_cosine",
        embedding_model=active_embedder.model_name,
        chunks_indexed=meta.indexed_chunks,
        embedding_dim=meta.embedding_dim,
        build_time_ms=elapsed_ms,
        model_unloaded_after=should_unload,
        index_size_kb=meta.index_size_kb,
        peak_rss_mb=mem_snap.process_rss_mb,
    )


def _reciprocal_rank_fusion(
    fts_hits: list[tuple[str, str, float]],
    sem_hits: list[tuple[str, str, float]],
    k_rrf: int = 60,
    fts_weight: float = 0.5,
    sem_weight: float = 0.5,
    top_k: int = 5,
) -> list[tuple[str, str, float, str]]:
    """Fuse FTS5 and semantic ranked lists via weighted Reciprocal Rank Fusion."""
    scores: dict[str, float] = {}
    doc_map: dict[str, str] = {}
    sources: dict[str, set[str]] = {}

    for rank, (chunk_id, doc_id, _s) in enumerate(fts_hits, start=1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + fts_weight / (k_rrf + rank)
        doc_map[chunk_id] = doc_id
        sources.setdefault(chunk_id, set()).add("fts5")

    for rank, (chunk_id, doc_id, _s) in enumerate(sem_hits, start=1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + sem_weight / (k_rrf + rank)
        doc_map[chunk_id] = doc_id
        sources.setdefault(chunk_id, set()).add("semantic")

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
    max_possible = (fts_weight + sem_weight) / (k_rrf + 1)
    return [
        (
            chunk_id,
            doc_map[chunk_id],
            round(raw / max_possible, 6),
            "+".join(sorted(sources[chunk_id])),
        )
        for chunk_id, raw in ranked
    ]


def search_documents(
    db: Session,
    query: str,
    mode: SearchMode = "fts",
    top_k: int = 5,
    embedder: TextEmbedder | None = None,
    index_dir: Path | None = None,
    unload_after: bool | None = None,
) -> DocumentSearchResponse:
    """Search indexed technical documents via FTS5, ONNX semantic, or hybrid RRF."""
    started = time.perf_counter()
    settings = get_settings()
    active_dir = index_dir or DEFAULT_INDEX_DIR
    effective_mode: SearchMode = mode
    degraded_reason: str | None = None
    candidates_k = max(top_k * 3, 10)

    ranked_items: list[tuple[str, str, float, str]] = []

    if mode == "fts":
        hits = search_fts5(db, query, top_k=top_k)
        ranked_items = [(cid, did, score, "fts5") for cid, did, score in hits]
    elif mode == "semantic":
        if not index_exists(active_dir):
            raise ValueError("Semantic vector index not built yet. Call POST /api/v1/documents/index/build first.")
        active_embedder = embedder or get_default_embedder()
        q_vec = active_embedder.embed([query], batch_size=1)[0]
        if settings.low_memory_mode if unload_after is None else unload_after:
            active_embedder.unload()
        hits = search_numpy_index(active_dir, q_vec, top_k=top_k)
        ranked_items = [(cid, did, score, "semantic_onnx") for cid, did, score in hits]
    else:  # hybrid
        fts_hits = search_fts5(db, query, top_k=candidates_k)
        if not index_exists(active_dir):
            effective_mode = "fts"
            degraded_reason = "vector_index_not_built_fallback_to_fts5"
            ranked_items = [(cid, did, score, "fts5") for cid, did, score in fts_hits[:top_k]]
        else:
            active_embedder = embedder or get_default_embedder()
            q_vec = active_embedder.embed([query], batch_size=1)[0]
            if settings.low_memory_mode if unload_after is None else unload_after:
                active_embedder.unload()
            sem_hits = search_numpy_index(active_dir, q_vec, top_k=candidates_k)
            ranked_items = _reciprocal_rank_fusion(
                fts_hits, sem_hits, k_rrf=60, fts_weight=0.5, sem_weight=0.5, top_k=top_k
            )

    # Hydrate attributed chunk metadata from SQLite.
    chunk_ids = [item[0] for item in ranked_items]
    hydrated: dict[str, tuple[DocumentChunk, Document]] = {}
    if chunk_ids:
        rows = db.execute(
            select(DocumentChunk, Document)
            .join(Document, Document.doc_id == DocumentChunk.doc_id)
            .where(DocumentChunk.chunk_id.in_(chunk_ids))
        ).all()
        for chunk_row, doc_row in rows:
            hydrated[chunk_row.chunk_id] = (chunk_row, doc_row)

    results: list[SearchResultItem] = []
    for rank, (chunk_id, doc_id, score, method) in enumerate(ranked_items, start=1):
        pair = hydrated.get(chunk_id)
        if pair is None:
            continue
        chunk_row, doc_row = pair
        results.append(
            SearchResultItem(
                rank=rank,
                doc_id=doc_id,
                chunk_id=chunk_id,
                title=doc_row.title,
                service=doc_row.service,
                doc_type=doc_row.doc_type,
                score=score,
                retrieval_method=method,
                snippet=_make_snippet(chunk_row.content),
                content=chunk_row.content,
            )
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    return DocumentSearchResponse(
        query=query,
        mode=mode,
        effective_mode=effective_mode,
        top_k=top_k,
        total_results=len(results),
        latency_ms=elapsed_ms,
        degraded_reason=degraded_reason,
        results=results,
    )
