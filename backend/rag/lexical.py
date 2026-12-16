"""Keyword retrieval over PostgreSQL chunks.

Semantic embeddings are excellent at paraphrases but can miss exact names,
course codes, and rare terms. This module adds a transparent lexical branch:

* candidate rows are filtered by the SAME `sql_visible` rules as the vector
  branch (permissions are never relaxed for keyword search);
* only indexed documents are considered;
* candidates are ranked by query-term coverage, term frequency and title match.

The result is fused with the semantic ranking in `retrieval.py` using
Reciprocal Rank Fusion. No external service or extra model is required.
"""
from __future__ import annotations

import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.authentication.permissions import sql_visible
from backend.database.models import Chunk, Document, DocumentStatus, User

_TOKEN = re.compile(r"[0-9A-Za-z\u0600-\u06ff]+", re.UNICODE)
_DIACRITICS = re.compile(r"[\u0617-\u061a\u064b-\u0652]")

_EN_STOP = {
    "the", "and", "for", "are", "but", "not", "you", "all", "any", "can",
    "had", "her", "was", "one", "our", "out", "has", "have", "from", "they",
    "this", "that", "with", "what", "when", "where", "which", "who", "why",
    "how", "does", "did", "its", "into", "about", "there", "their", "them",
    "these", "those", "then", "than", "over", "under", "such", "also", "may",
    "must", "should", "would", "could", "will", "shall", "been", "being",
}
_AR_STOP = {
    "في", "من", "على", "إلى", "الى", "عن", "أن", "ان", "إن", "او", "أو", "و",
    "ثم", "هو", "هي", "هم", "هذا", "هذه", "ذلك", "تلك", "التي", "الذي", "الذين",
    "ما", "ماذا", "لماذا", "كيف", "هل", "كان", "كانت", "يكون", "مع", "بين",
    "كل", "بعض", "غير", "حيث", "حين", "قد", "لقد", "لا", "لم", "لن", "له",
    "لها", "لهم", "به", "بها", "منه", "منها", "عليه", "عليها", "اذا", "إذا",
    "أي", "اي", "أية", "اية", "كما", "لكن", "حتى", "عند", "عندما", "يمكن",
    "يجب", "تم", "يتم", "هناك", "هنا", "أكثر", "اكثر", "أقل", "اقل",
}

STOPWORDS = _EN_STOP | _AR_STOP


def normalize(text: str) -> str:
    text = text.lower()
    text = _DIACRITICS.sub("", text)
    text = re.sub("[إأآٱ]", "ا", text)
    text = text.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    return " ".join(text.split())


def tokenize(text: str, *, keep_stopwords: bool = False) -> list[str]:
    tokens = _TOKEN.findall(normalize(text))
    if keep_stopwords:
        return [t for t in tokens if len(t) >= 2]
    return [t for t in tokens if len(t) >= 2 and t not in STOPWORDS]


def query_terms(question: str, *, limit: int = 12) -> list[str]:
    """Distinct query terms in question order (longest/rarest first-ish)."""
    seen: set[str] = set()
    out: list[str] = []
    for token in tokenize(question):
        if token in seen:
            continue
        seen.add(token)
        out.append(token)
    # Very long words are usually specific; shorter common words still help.
    out.sort(key=lambda t: (len(t), t), reverse=True)
    return out[:limit]


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _score(question: str, terms: list[str], chunk_text: str, title: str) -> float:
    text_norm = normalize(chunk_text)
    text_tokens = set(tokenize(chunk_text, keep_stopwords=True))
    term_set = set(terms)
    matched = term_set & text_tokens
    if not matched:
        # Substring fallback for Arabic morphology / partial words.
        matched = {t for t in term_set if t in text_norm}
    coverage = len(matched) / max(1, len(term_set))
    if coverage == 0:
        return 0.0

    # Term frequency, capped so one repeated word cannot dominate.
    freq = sum(min(text_norm.count(t), 3) for t in matched) / max(1, len(matched) * 3)
    title_tokens = set(tokenize(title, keep_stopwords=True))
    title_coverage = len(term_set & title_tokens) / max(1, len(term_set))
    q_norm = normalize(question)
    phrase = 1.0 if len(q_norm) >= 8 and q_norm in text_norm else 0.0

    return round(0.55 * coverage + 0.20 * freq + 0.15 * title_coverage + 0.10 * phrase, 6)


def lexical_search(
    db: Session,
    user: User,
    question: str,
    *,
    limit: int = 200,
) -> list[tuple[Chunk, Document, float]]:
    """Return visible indexed chunks matching query terms, best first.

    The SQL prefilter keeps the candidate set bounded. Final scoring and
    ordering happen in Python so the behaviour is identical on SQLite and
    PostgreSQL.
    """
    terms = query_terms(question)
    if not terms:
        return []

    clauses = []
    for term in terms[:10]:
        clauses.append(Chunk.text.ilike(f"%{_escape_like(term)}%"))
    query = (
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.status == DocumentStatus.INDEXED)
        .where(or_(*clauses))
        .limit(max(1, limit))
    )
    query = sql_visible(query, user)  # same permission layer as vector retrieval
    rows = db.execute(query).all()

    scored = [
        (chunk, document, _score(question, terms, chunk.text, document.title))
        for chunk, document in rows
    ]
    scored = [row for row in scored if row[2] > 0]
    scored.sort(key=lambda row: row[2], reverse=True)
    return scored
