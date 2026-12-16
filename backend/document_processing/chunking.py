"""Chunking.

Split page text into pieces of about `chunk_size` (800) characters with
`overlap` (120) character overlap. Splits respect paragraphs and Arabic/English
sentence endings. A chunk NEVER crosses a page boundary — chunking is applied
per page, which is what makes page citations accurate.
"""
from __future__ import annotations

import re

from backend.document_processing.cleaning import clean_text

# Sentence-ending punctuation: English . ! ? …  +  Arabic ؟ !  + newline boundary.
_SENTENCE_SPLIT = re.compile(r"(?<=[\.!\?…؟!])\s+")
_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n")

DEFAULT_CHUNK_SIZE = 800
DEFAULT_OVERLAP = 120


def _sentence_units(text: str) -> list[str]:
    """Flatten text into sentence units; paragraph breaks act as boundaries."""
    units: list[str] = []
    for para in _PARAGRAPH_SPLIT.split(text):
        para = para.strip()
        if not para:
            continue
        for sent in _SENTENCE_SPLIT.split(para):
            sent = sent.strip()
            if sent:
                units.append(sent)
    return units


def _split_oversized(text: str, max_len: int) -> list[str]:
    """Hard-split a single unit longer than max_len (word boundary if possible)."""
    if len(text) <= max_len:
        return [text]
    pieces: list[str] = []
    remaining = text
    while len(remaining) > max_len:
        window = remaining[:max_len]
        # prefer breaking at whitespace inside the window
        cut = max(window.rfind(" "), window.rfind("\n"), window.rfind("\u00a0"))
        cut = cut + 1 if cut > max_len // 2 else max_len
        piece = remaining[:cut].strip()
        if piece:
            pieces.append(piece)
        remaining = remaining[cut:].strip()
    if remaining:
        pieces.append(remaining)
    return pieces


def _overlap_tail(chunk: str, overlap: int) -> str:
    """Last `overlap` characters of a chunk, trimmed to a word boundary."""
    if overlap <= 0 or len(chunk) <= overlap:
        return chunk.strip() if overlap <= 0 else chunk[-overlap:].lstrip()
    tail = chunk[-overlap:]
    # don't start mid-word if we can avoid it
    sp = max(tail.find(" "), tail.find("\n"))
    if 0 <= sp < len(tail) - 1:
        tail = tail[sp + 1 :]
    return tail.strip()


def chunk_text(text: str, chunk_size: int = DEFAULT_CHUNK_SIZE, overlap: int = DEFAULT_OVERLAP) -> list[str]:
    """Chunk one page's text. Guarantees: no empty chunks; len(chunk) <= chunk_size."""
    text = clean_text(text)
    if not text:
        return []
    if overlap < 0:
        overlap = 0
    overlap = min(overlap, max(0, chunk_size // 2))

    units = _sentence_units(text)
    max_piece = max(1, chunk_size - overlap)

    chunks: list[str] = []
    current = ""
    for unit in units:
        for piece in _split_oversized(unit, max_piece):
            if not piece:
                continue
            candidate = f"{current} {piece}".strip() if current else piece
            if current and len(candidate) > chunk_size:
                chunks.append(current.strip())
                tail = _overlap_tail(current, overlap)
                current = f"{tail} {piece}".strip() if tail else piece
                if len(current) > chunk_size:  # safety net
                    current = piece
            else:
                current = candidate
    if current.strip():
        chunks.append(current.strip())
    return [c for c in chunks if c]


def chunk_page(
    page_text: str, page_number: int, chunk_size: int = DEFAULT_CHUNK_SIZE, overlap: int = DEFAULT_OVERLAP
) -> list[dict]:
    """Chunk a single page; returns dicts with page_number + per-page chunk_index."""
    out = []
    for idx, piece in enumerate(chunk_text(page_text, chunk_size, overlap)):
        out.append({"page_number": page_number, "chunk_index": idx, "text": piece})
    return out


def chunk_pages(pages, chunk_size: int = DEFAULT_CHUNK_SIZE, overlap: int = DEFAULT_OVERLAP) -> list[dict]:
    """Chunk many pages (iterable of (page_number, text)). Never crosses pages."""
    out: list[dict] = []
    for page_number, page_text in pages:
        out.extend(chunk_page(page_text, page_number, chunk_size, overlap))
    return out
