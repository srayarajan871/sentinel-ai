"""SQLite FTS5 BM25 keyword retrieval with safe query sanitization."""

import re

from sqlalchemy import text
from sqlalchemy.orm import Session


TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "in", "is", "it", "of", "on", "or", "the", "to", "what", "why",
        "with", "this", "that", "how", "can", "do", "does",
    }
)


def build_fts_match_query(raw_query: str) -> str:
    """Convert arbitrary user text into a safe FTS5 OR query without syntax errors."""
    tokens = [tok.lower() for tok in TOKEN_RE.findall(raw_query)]
    if not tokens:
        return ""
    filtered = [t for t in tokens if len(t) > 1 and t not in STOPWORDS]
    selected = filtered if filtered else tokens
    # Deduplicate while preserving order; quote tokens defensively for FTS5.
    unique_tokens = list(dict.fromkeys(selected))[:24]
    return " OR ".join(f'"{tok}"' for tok in unique_tokens)


def search_fts5(
    db: Session,
    query: str,
    top_k: int = 5,
) -> list[tuple[str, str, float]]:
    """Run SQLite FTS5 BM25 search returning (chunk_id, doc_id, normalized_score)."""
    match_expr = build_fts_match_query(query)
    if not match_expr:
        return []

    rows = db.execute(
        text(
            """
            SELECT chunk_id, doc_id, bm25(document_chunks_fts, 2.0, 1.0) AS rank_score
            FROM document_chunks_fts
            WHERE document_chunks_fts MATCH :q
            ORDER BY rank_score ASC
            LIMIT :limit
            """
        ),
        {"q": match_expr, "limit": top_k},
    ).all()

    # SQLite bm25() returns negative scores where lower = better match.
    results: list[tuple[str, str, float]] = []
    for chunk_id, doc_id, raw_score in rows:
        pos = max(0.0, -float(raw_score))
        normalized = round(pos / (1.0 + pos), 6)
        results.append((str(chunk_id), str(doc_id), normalized))
    return results
