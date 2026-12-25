"""Lightweight TXT, Markdown, and PDF text extraction and cleanup."""

import io
from pathlib import Path
import re
from typing import BinaryIO

from pypdf import PdfReader


MULTISPACE_RE = re.compile(r"[ \t]+")
MULTINEWLINE_RE = re.compile(r"\n{3,}")


def clean_text(raw: str) -> str:
    """Normalize whitespace and line endings while preserving paragraph breaks."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", " ")
    cleaned_lines = [MULTISPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    joined = "\n".join(cleaned_lines)
    return MULTINEWLINE_RE.sub("\n\n", joined).strip()


def extract_text_from_bytes(data: bytes, filename: str) -> tuple[str, str]:
    """Extract and clean text from .txt, .md, or .pdf bytes.

    Returns (cleaned_text, doc_type).
    """
    ext = Path(filename).suffix.lower()
    if ext in (".txt", ".md"):
        return clean_text(data.decode("utf-8-sig", errors="replace")), ext.lstrip(".")
    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        pages: list[str] = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text.strip():
                pages.append(page_text)
        return clean_text("\n\n".join(pages)), "pdf"
    raise ValueError(f"Unsupported document extension '{ext}'. Allowed: .txt, .md, .pdf")


def extract_text_from_file(path: Path) -> tuple[str, str]:
    """Read and extract cleaned text from a file on disk."""
    return extract_text_from_bytes(path.read_bytes(), path.name)


def extract_text_from_stream(stream: BinaryIO, filename: str) -> tuple[str, str]:
    """Read and extract cleaned text from a binary file-like object."""
    return extract_text_from_bytes(stream.read(), filename)
