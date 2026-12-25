"""Deterministic overlapping document chunker for technical runbooks."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class TextChunk:
    """Single document chunk with lightweight token estimate."""

    chunk_index: int
    content: str
    token_estimate: int


def estimate_tokens(text: str) -> int:
    """Approximate subword token count without loading a tokenizer."""
    words = len(text.split())
    return max(1, int(math.ceil(words * 1.3))) if words else 0


def chunk_text(
    text: str,
    chunk_size_words: int = 160,
    overlap_words: int = 30,
) -> list[TextChunk]:
    """Split cleaned text into overlapping word-bounded chunks.

    Prefers small chunk counts tailored for 8 GB RAM and 2048-4096 LLM context windows.
    """
    if chunk_size_words <= 0:
        raise ValueError("chunk_size_words must be positive.")
    if overlap_words < 0 or overlap_words >= chunk_size_words:
        raise ValueError("overlap_words must satisfy 0 <= overlap_words < chunk_size_words.")

    words = text.split()
    if not words:
        return []

    if len(words) <= chunk_size_words:
        content = " ".join(words)
        return [TextChunk(chunk_index=0, content=content, token_estimate=estimate_tokens(content))]

    step = chunk_size_words - overlap_words
    chunks: list[TextChunk] = []
    start = 0
    idx = 0
    while start < len(words):
        end = min(start + chunk_size_words, len(words))
        content = " ".join(words[start:end])
        chunks.append(
            TextChunk(chunk_index=idx, content=content, token_estimate=estimate_tokens(content))
        )
        if end >= len(words):
            break
        start += step
        idx += 1

    return chunks
