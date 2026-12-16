"""Lightweight, offline reranking.

A cross-encoder reranker (e.g. BGE-reranker) can be plugged in later. This
baseline is deliberately dependency-free and explainable: it combines the
semantic score, query-term coverage, title match, phrase match and a small
history bonus. It is used only to order retrieved passages; the raw similarity
score is never presented to users as an answer-confidence value.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from backend.rag.lexical import normalize, tokenize
from backend.rag.query import is_followup

if TYPE_CHECKING:  # avoid a circular import at runtime
    from backend.rag.retrieval import RetrievedChunk


def _coverage(terms: set[str], text: str) -> float:
    if not terms:
        return 0.0
    tokens = set(tokenize(text, keep_stopwords=True))
    matched = terms & tokens
    if not matched:
        matched = {t for t in terms if t in normalize(text)}
    return len(matched) / len(terms)


def rerank_chunks(
    question: str,
    chunks: list["RetrievedChunk"],
    *,
    history_text: str = "",
    top_k: int | None = None,
) -> list["RetrievedChunk"]:
    """Score and order candidates; keep one chunk per document page first."""
    q_terms = set(tokenize(question))
    history_terms = set(tokenize(history_text)) if is_followup(question) and history_text else set()
    q_norm = normalize(question)

    for chunk in chunks:
        text = chunk.text or ""
        semantic = chunk.semantic_score if chunk.semantic_score is not None else 0.0
        lexical = chunk.lexical_score or 0.0
        coverage = _coverage(q_terms, text)
        title_coverage = _coverage(q_terms, chunk.document_title)
        phrase = 1.0 if len(q_norm) >= 8 and q_norm in normalize(text) else 0.0
        history_bonus = 0.0
        if history_terms:
            history_bonus = 0.10 * _coverage(history_terms, text)

        score = (
            0.48 * semantic
            + 0.18 * lexical
            + 0.22 * coverage
            + 0.08 * title_coverage
            + 0.04 * phrase
            + history_bonus
        )
        chunk.rerank_score = round(score, 6)

    ordered = sorted(
        chunks,
        key=lambda c: (c.rerank_score if c.rerank_score is not None else 0.0, c.score),
        reverse=True,
    )

    # Prefer distinct pages for citations. If there are too few pages, fill
    # with the remaining chunks rather than returning fewer results.
    selected: list["RetrievedChunk"] = []
    seen_pages: set[tuple[int, int]] = set()
    for chunk in ordered:
        key = (chunk.document_id, chunk.page_number)
        if key in seen_pages:
            continue
        selected.append(chunk)
        seen_pages.add(key)
        if top_k is not None and len(selected) >= top_k:
            return selected

    if top_k is not None:
        for chunk in ordered:
            if chunk in selected:
                continue
            selected.append(chunk)
            if len(selected) >= top_k:
                break
    return selected
