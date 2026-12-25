"""Unit tests for extraction, chunking, FTS5 sanitization, NumPy index, and mock hybrid RAG."""

import hashlib
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy.orm import Session

from backend.evaluation.retrieval_eval import evaluate_retrieval_modes
from backend.rag.chunker import chunk_text
from backend.rag.extractor import extract_text_from_file
from backend.rag.fts_retriever import build_fts_match_query
from backend.rag.service import build_vector_index, ingest_documents_directory, search_documents
from backend.rag.vector_store import save_numpy_index, search_numpy_index
from scripts.generate_docs import generate_docs


class DeterministicHashEmbedder:
    """Offline bag-of-words hashed embedder used strictly for unit/integration tests."""

    model_name = "mock-hash-embedder"

    def __init__(self, dim: int = 64) -> None:
        self.dim = dim
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def embed(self, texts: list[str], batch_size: int = 16) -> np.ndarray:
        self._loaded = True
        vecs = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            for tok in text.lower().split():
                clean = "".join(ch for ch in tok if ch.isalnum() or ch == "_")
                if not clean:
                    continue
                bucket = int(hashlib.md5(clean.encode("utf-8")).hexdigest()[:8], 16) % self.dim
                vecs[row_idx, bucket] += 1.0
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms = np.clip(norms, a_min=1e-9, a_max=None)
        return vecs / norms

    def unload(self) -> None:
        self._loaded = False


@pytest.mark.unit
def test_chunker_overlap_and_bounds() -> None:
    text = " ".join(f"word{i}" for i in range(400))
    chunks = chunk_text(text, chunk_size_words=160, overlap_words=30)
    assert len(chunks) == 3
    assert chunks[0].chunk_index == 0
    assert chunks[-1].chunk_index == 2
    assert chunks[0].token_estimate > 0
    # Verify 30-word overlap between chunk 0 and chunk 1.
    tail_0 = chunks[0].content.split()[-30:]
    head_1 = chunks[1].content.split()[:30]
    assert tail_0 == head_1


@pytest.mark.unit
def test_fts_query_sanitizer_handles_special_chars() -> None:
    q = build_fts_match_query('Why are "ERR_DB_TIMEOUT" & CORP102 failing?')
    assert '"err_db_timeout"' in q
    assert '"corp102"' in q
    assert "OR" in q
    assert build_fts_match_query("!!! ???") == ""


@pytest.mark.unit
def test_generate_20_docs_and_extract_txt_and_pdf(tmp_path: Path) -> None:
    manifest_path = Path(__file__).resolve().parent.parent.parent / "datasets" / "generated" / "scenario_manifest.json"
    summary = generate_docs(tmp_path / "docs", manifest_path)
    assert summary["total_documents"] == 20
    assert summary["txt_count"] == 16
    assert summary["pdf_count"] == 4
    assert summary["manifest_doc_ids_matched"] == 20

    # Verify real PDF text extraction via pypdf.
    pdf_text, pdf_type = extract_text_from_file(tmp_path / "docs" / "doc_003_legal_entity_mismatch_runbook.pdf")
    assert pdf_type == "pdf"
    assert "ERR_LEGAL_ENTITY_MISMATCH" in pdf_text
    assert "entity-routing-service" in pdf_text


@pytest.mark.unit
def test_numpy_cosine_vector_store_ranking(tmp_path: Path) -> None:
    vectors = np.array(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.8, 0.6, 0.0, 0.0],
        ],
        dtype=np.float32,
    )
    meta = save_numpy_index(tmp_path / "idx", ["C1", "C2", "C3"], ["D1", "D2", "D3"], vectors)
    assert meta.indexed_chunks == 3
    assert meta.embedding_dim == 4

    hits = search_numpy_index(tmp_path / "idx", np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32), top_k=2)
    assert [h[0] for h in hits] == ["C1", "C3"]


@pytest.mark.unit
def test_rag_fts_semantic_hybrid_and_eval_with_mock_embedder(
    temp_db_session: Session, tmp_path: Path
) -> None:
    docs_dir = Path(__file__).resolve().parent.parent.parent / "datasets" / "documentation"
    gt_path = Path(__file__).resolve().parent.parent.parent / "datasets" / "generated" / "ground_truth.json"

    ingest_res = ingest_documents_directory(temp_db_session, docs_dir)
    assert ingest_res.ingestion_run.records_inserted == 20
    assert ingest_res.total_chunks_created >= 20
    assert ingest_res.errors == []

    # Re-ingest should skip all unchanged documents via SHA-256 hash.
    re_res = ingest_documents_directory(temp_db_session, docs_dir)
    assert re_res.ingestion_run.duplicates_skipped == 20

    # FTS5 keyword search works before vector index exists.
    fts = search_documents(temp_db_session, "ERR_DB_TIMEOUT ledger timeout", mode="fts", top_k=3, index_dir=tmp_path / "idx")
    assert fts.effective_mode == "fts"
    assert fts.results[0].doc_id == "DOC-009"

    # Hybrid gracefully falls back to FTS5 if vector index is missing.
    fb = search_documents(temp_db_session, "legal entity mismatch", mode="hybrid", top_k=3, index_dir=tmp_path / "idx")
    assert fb.effective_mode == "fts"
    assert fb.degraded_reason == "vector_index_not_built_fallback_to_fts5"

    # Build vector index using offline deterministic mock embedder; verify unload_after works.
    mock_embedder = DeterministicHashEmbedder()
    build = build_vector_index(
        db=temp_db_session,
        embedder=mock_embedder,
        index_dir=tmp_path / "idx",
        batch_size=8,
        unload_after=True,
    )
    assert build.chunks_indexed == ingest_res.total_chunks_created
    assert build.model_unloaded_after is True
    assert mock_embedder.is_loaded is False

    # Semantic & hybrid search now return attributed results.
    hyb = search_documents(
        temp_db_session,
        "legal entity mismatch routing",
        mode="hybrid",
        top_k=3,
        embedder=mock_embedder,
        index_dir=tmp_path / "idx",
        unload_after=True,
    )
    assert hyb.effective_mode == "hybrid"
    assert hyb.results[0].doc_id in ("DOC-003", "DOC-004")

    # Evaluation harness computes real Precision@K, Recall@K, MRR.
    eval_out = evaluate_retrieval_modes(
        db=temp_db_session,
        ground_truth_path=gt_path,
        modes=("fts", "semantic", "hybrid"),
        k_values=(1, 3, 5),
        embedder=mock_embedder,
        index_dir=tmp_path / "idx",
    )
    assert eval_out["scenario_count"] == 30
    assert eval_out["modes"]["fts"]["mrr"] > 0.7
    assert eval_out["modes"]["hybrid"]["metrics_by_k"]["@3"]["recall"] > 0.7
