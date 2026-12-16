"""Answer generation (Step 7) + citation validation.

The LLM is asked to answer only from retrieved context and to cite sources as
[1], [2], ... After generation we validate the citation numbers against the
actual retrieved sources. Invalid citations are removed and reported in the
response metadata; they are never presented as if they were real.

Similarity/rerank scores are internal ordering signals. They are NOT an
answer-confidence percentage and should not be displayed as one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.database.models import User
from backend.document_processing.language import detect_language
from backend.embeddings.base import EmbeddingProvider
from backend.rag.llm import LLM, get_llm
from backend.rag.prompts import (
    NOT_ENOUGH_INFO,
    NOT_ENOUGH_INFO_AR,
    build_system_prompt,
    build_user_prompt,
    not_enough_info_text,
)
from backend.rag.retrieval import RetrievedChunk, retrieve
from backend.rag.vector_store import VectorStore

# Accept ASCII and full-width brackets, and grouped citations such as
# "[1, 2]" / "[1، 2]" / "【1】【2】". Models occasionally emit full-width
# brackets even when asked for [n].
_CITATION = re.compile(r"[\[【]\s*(\d+(?:\s*[,،]\s*\d+)*)\s*[\]】]")

# Informational fallback when a real LLM isn't configured but chunks WERE found.
LLM_NOT_CONFIGURED = "answer generation is unavailable: no LLM is configured. Relevant sources are attached."


@dataclass
class SourceCitation:
    index: int  # [1], [2], ...
    chunk_id: int
    document_id: int
    document_title: str
    page_number: int
    score: float
    snippet: str
    cited: bool  # whether [n] appeared in the answer text


@dataclass
class AnswerResult:
    answer: str
    sources: list[SourceCitation] = field(default_factory=list)
    retrieved: int = 0
    llm_called: bool = False
    llm: str = ""
    language_hint: str = ""
    not_enough_information: bool = False
    citations_valid: bool = True
    invalid_citations: list[int] = field(default_factory=list)
    grounded: bool = True
    warning: str | None = None

    def to_dict(self) -> dict:
        return {
            "answer": self.answer,
            "sources": [vars(s) for s in self.sources],
            "retrieved": self.retrieved,
            "llm_called": self.llm_called,
            "llm": self.llm,
            "not_enough_information": self.not_enough_information,
            "citations_valid": self.citations_valid,
            "invalid_citations": self.invalid_citations,
            "grounded": self.grounded,
            "warning": self.warning,
        }


@dataclass
class PreparedAnswer:
    """Everything needed before calling the LLM (also used by streaming)."""

    chunks: list[RetrievedChunk]
    sources: list[SourceCitation]
    messages: list[dict]
    llm: LLM
    language_hint: str


@dataclass
class CitationReport:
    cited: set[int]
    invalid: set[int]
    cleaned_text: str


def _parse_parts(raw: str) -> list[int]:
    parts: list[int] = []
    for part in re.split(r"[,،]", raw):
        part = part.strip()
        if part.isdigit():
            parts.append(int(part))
    return parts


def parse_cited_indices(answer_text: str, n_sources: int) -> set[int]:
    """Return 1-based source indices actually cited in the answer.

    Supports [1], [1, 2], [1، 2], 【1】 and combinations. Indices outside the
    retrieved source range are ignored (the model must not invent citations).
    """
    cited: set[int] = set()
    for match in _CITATION.finditer(answer_text):
        for index in _parse_parts(match.group(1)):
            if 1 <= index <= n_sources:
                cited.add(index)
    return cited


def validate_citations(answer_text: str, n_sources: int) -> CitationReport:
    """Remove citation numbers that do not refer to a retrieved source.

    Valid citations are normalized to `[n]` or `[n, m]`. If a group contains a
    mix of valid and invalid numbers, only the valid numbers are kept. A group
    with no valid number is removed entirely. The caller receives both the
    cleaned text and the invalid numbers for observability.
    """
    cited: set[int] = set()
    invalid: set[int] = set()

    def replace(match: re.Match[str]) -> str:
        keep: list[int] = []
        for index in _parse_parts(match.group(1)):
            if 1 <= index <= n_sources:
                if index not in keep:
                    keep.append(index)
                cited.add(index)
            else:
                invalid.add(index)
        return "[" + ", ".join(str(i) for i in keep) + "]" if keep else ""

    cleaned = _CITATION.sub(replace, answer_text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned).strip()
    return CitationReport(cited=cited, invalid=invalid, cleaned_text=cleaned)


def _is_not_enough(answer_text: str) -> bool:
    text = answer_text.strip().lower()
    return (
        text == NOT_ENOUGH_INFO
        or text == NOT_ENOUGH_INFO_AR.lower()
        or NOT_ENOUGH_INFO in text
        or NOT_ENOUGH_INFO_AR.lower() in text
    )


def prepare_answer(
    db: Session,
    user: User,
    question: str,
    *,
    store: VectorStore,
    embeddings: EmbeddingProvider,
    settings: Settings | None = None,
    llm: LLM | None = None,
    history_text: str = "",
    top_k: int | None = None,
) -> PreparedAnswer | AnswerResult:
    """Retrieve context and build the LLM messages, or return an early result."""
    settings = settings or get_settings()
    language = detect_language(question)
    chunks = retrieve(
        db,
        user,
        question,
        store=store,
        embeddings=embeddings,
        settings=settings,
        top_k=top_k,
        history_text=history_text,
    )

    # If no relevant chunks are found, the LLM is NOT called.
    if not chunks:
        return AnswerResult(
            answer=not_enough_info_text(language),
            sources=[],
            retrieved=0,
            llm_called=False,
            language_hint=language,
            not_enough_information=True,
            citations_valid=True,
            grounded=True,
        )

    llm = llm or get_llm(settings)
    messages = [
        {"role": "system", "content": build_system_prompt(user.role_name)},
        {
            "role": "user",
            "content": build_user_prompt(question, chunks, history_text=history_text),
        },
    ]
    sources = [
        SourceCitation(
            index=i + 1,
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            document_title=c.document_title,
            page_number=c.page_number,
            score=c.score,
            snippet=_snippet(c.text),
            cited=False,
        )
        for i, c in enumerate(chunks)
    ]
    return PreparedAnswer(
        chunks=chunks,
        sources=sources,
        messages=messages,
        llm=llm,
        language_hint=language,
    )


def finalize_answer(answer_text: str, prepared: PreparedAnswer) -> AnswerResult:
    """Validate citations and build the final result (shared by sync/stream)."""
    report = validate_citations(answer_text, len(prepared.sources))
    for source in prepared.sources:
        source.cited = source.index in report.cited

    not_enough = _is_not_enough(report.cleaned_text)
    citations_valid = not report.invalid
    grounded = bool(not_enough or (report.cited and citations_valid))

    warning: str | None = None
    if report.invalid:
        warning = (
            "Some citation numbers did not match the retrieved sources and were removed. "
            "Review the answer against the listed sources."
        )
    elif not not_enough and not report.cited:
        warning = "The answer did not cite a retrieved source. Review it against the sources before relying on it."

    return AnswerResult(
        answer=report.cleaned_text,
        sources=prepared.sources,
        retrieved=len(prepared.chunks),
        llm_called=True,
        llm=getattr(prepared.llm, "name", "unknown"),
        language_hint=prepared.language_hint,
        not_enough_information=not_enough,
        citations_valid=citations_valid,
        invalid_citations=sorted(report.invalid),
        grounded=grounded,
        warning=warning,
    )


def answer_question(
    db: Session,
    user: User,
    question: str,
    *,
    store: VectorStore,
    embeddings: EmbeddingProvider,
    settings: Settings | None = None,
    llm: LLM | None = None,
    history_text: str = "",
    top_k: int | None = None,
) -> AnswerResult:
    settings = settings or get_settings()
    prepared = prepare_answer(
        db,
        user,
        question,
        store=store,
        embeddings=embeddings,
        settings=settings,
        llm=llm,
        history_text=history_text,
        top_k=top_k,
    )
    if isinstance(prepared, AnswerResult):
        return prepared

    try:
        answer_text = prepared.llm.complete(prepared.messages, temperature=settings.llm_temperature)
    except Exception as exc:  # LLM unavailable -> don't fabricate an answer
        return AnswerResult(
            answer=f"{LLM_NOT_CONFIGURED} ({exc})",
            sources=prepared.sources,
            retrieved=len(prepared.chunks),
            llm_called=True,
            llm=getattr(prepared.llm, "name", "unknown"),
            language_hint=prepared.language_hint,
            citations_valid=False,
            grounded=False,
            warning="The language model could not be reached. Only the retrieved sources are available.",
        )

    return finalize_answer(answer_text, prepared)


def _snippet(text: str, max_len: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= max_len else text[:max_len].rsplit(" ", 1)[0] + "…"
