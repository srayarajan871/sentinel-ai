"""Lightweight NumPy cosine similarity vector index (no FAISS required)."""

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np


EMBEDDINGS_FILE = "embeddings.npy"
META_FILE = "chunk_ids.json"


@dataclass(frozen=True)
class IndexMetadata:
    """Compact on-disk metadata for the NumPy vector index."""

    indexed_chunks: int
    embedding_dim: int
    index_size_kb: float


def save_numpy_index(
    index_dir: Path,
    chunk_ids: list[str],
    doc_ids: list[str],
    vectors: np.ndarray,
) -> IndexMetadata:
    """Persist L2-normalized float32 embeddings and chunk ID mapping."""
    index_dir.mkdir(parents=True, exist_ok=True)
    emb_path = index_dir / EMBEDDINGS_FILE
    meta_path = index_dir / META_FILE

    normed = np.asarray(vectors, dtype=np.float32)
    if normed.ndim != 2:
        raise ValueError("Embeddings array must be 2D (n_chunks, dim).")
    if len(chunk_ids) != normed.shape[0] or len(doc_ids) != normed.shape[0]:
        raise ValueError("chunk_ids, doc_ids, and embeddings row counts must match.")

    np.save(emb_path, normed)
    meta_payload = {
        "vector_backend": "numpy_cosine",
        "chunk_ids": chunk_ids,
        "doc_ids": doc_ids,
        "embedding_dim": int(normed.shape[1]),
    }
    meta_path.write_text(json.dumps(meta_payload), encoding="utf-8")

    size_kb = round((emb_path.stat().st_size + meta_path.stat().st_size) / 1024, 2)
    return IndexMetadata(
        indexed_chunks=len(chunk_ids),
        embedding_dim=int(normed.shape[1]),
        index_size_kb=size_kb,
    )


def index_exists(index_dir: Path) -> bool:
    """Return True if both embeddings and metadata files are present."""
    return (index_dir / EMBEDDINGS_FILE).exists() and (index_dir / META_FILE).exists()


def get_index_metadata(index_dir: Path) -> IndexMetadata | None:
    """Read compact index metadata without loading embeddings into RAM."""
    if not index_exists(index_dir):
        return None
    emb_path = index_dir / EMBEDDINGS_FILE
    meta_path = index_dir / META_FILE
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    size_kb = round((emb_path.stat().st_size + meta_path.stat().st_size) / 1024, 2)
    return IndexMetadata(
        indexed_chunks=len(meta.get("chunk_ids", [])),
        embedding_dim=int(meta.get("embedding_dim", 0)),
        index_size_kb=size_kb,
    )


def search_numpy_index(
    index_dir: Path,
    query_vector: np.ndarray,
    top_k: int = 5,
) -> list[tuple[str, str, float]]:
    """Run exact cosine similarity via NumPy dot product over L2-normalized vectors."""
    if not index_exists(index_dir):
        raise FileNotFoundError(f"Vector index not found at {index_dir}.")

    vectors = np.load(index_dir / EMBEDDINGS_FILE, mmap_mode="r")
    meta = json.loads((index_dir / META_FILE).read_text(encoding="utf-8"))
    chunk_ids: list[str] = meta["chunk_ids"]
    doc_ids: list[str] = meta["doc_ids"]

    if len(chunk_ids) == 0:
        return []

    q = np.asarray(query_vector, dtype=np.float32).reshape(-1)
    q_norm = float(np.linalg.norm(q))
    if q_norm > 1e-9:
        q = q / q_norm

    scores = np.asarray(vectors @ q, dtype=np.float32)
    k = min(top_k, len(chunk_ids))
    if k == len(chunk_ids):
        top_indices = np.argsort(-scores)
    else:
        part = np.argpartition(-scores, k - 1)[:k]
        top_indices = part[np.argsort(-scores[part])]

    return [
        (chunk_ids[int(i)], doc_ids[int(i)], round(float(scores[int(i)]), 6))
        for i in top_indices
    ]
