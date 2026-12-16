"""Secure retrieval (Step 6) + hybrid search + reranking.

Pipeline:
1. Prepare the query (follow-up questions borrow recent conversation terms).
2. Semantic search in ChromaDB, filtered by the user's permission metadata.
3. Lexical search in PostgreSQL, filtered by the SAME `sql_visible` rules.
4. Fuse both rankings with Reciprocal Rank Fusion (RRF).
5. Rerank and keep the best, page-diverse passages within the context budget.
6. Re-check every hit against PostgreSQL (`sql_visible`, `status == indexed`,
   `can_view_document`) before it can reach the LLM.

Permissions are applied more than once on purpose. A bug in the vector store
must not leak a restricted document.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.permissions import can_view_document, chroma_where, sql_visible
from backend.config import Settings, get_settings
from backend.database.models import Chunk, Document, DocumentStatus, User
from backend.embeddings.base import EmbeddingProvider
from backend.rag.lexical import lexical_search
from backend.rag.query import prepare_retrieval_query
from backend.rag.rerank import rerank_chunks
from backend.rag.vector_store import VectorHit, VectorStore

FETCH_MULTIPLIER = 5  # ask Chroma for 3x the results needed


@dataclass
class RetrievedChunk:
    chunk_id: int
    document_id: int
    document_title: str
    page_number: int
    text: str  # text from PostgreSQL (source of truth), not the vector store
    score: float  # best single-retriever score (semantic when available)
    access_level: str
    language: str
    semantic_score: float | None = None
    lexical_score: float = 0.0
    fusion_score: float = 0.0
    rerank_score: float | None = None


def retrieve(
    db: Session,
    user: User,
    question: str,
    *,
    store: VectorStore,
    embeddings: EmbeddingProvider,
    settings: Settings | None = None,
    top_k: int | None = None,
    min_relevance: float | None = None,
    history_text: str = "",
) -> list[RetrievedChunk]:
    settings = settings or get_settings()
    k = top_k if top_k is not None else settings.top_k
    threshold = min_relevance if min_relevance is not None else settings.min_relevance
    if not question.strip() or k <= 0:
        return []

    search_query = prepare_retrieval_query(
        question,
        history_text,
        max_chars=settings.followup_context_chars,
    )

    # 1. Semantic branch: embed + Chroma query with permission metadata.
    query_vector = embeddings.embed_query(search_query)
    where = chroma_where(user)
    hits = store.query(query_vector, where=where, n_results=max(k * FETCH_MULTIPLIER, settings.lexical_candidates))
    semantic = _semantic_candidates(db, user, hits, threshold=threshold, limit=max(k * FETCH_MULTIPLIER, k))

    # 2. Lexical branch: exact names/codes/terms, same permission rules.
    lexical_rows = []
    if settings.hybrid_search_enabled:
        lexical_rows = lexical_search(db, user, search_query, limit=settings.lexical_candidates)

    # 3. Fuse. With hybrid search disabled the pipeline is exactly the old
    # semantic-only path (useful for A/B diagnosis).
    if settings.hybrid_search_enabled:
        candidates = _fuse(semantic, lexical_rows, rrf_k=settings.rrf_k)
    else:
        candidates = semantic

    # 4. Rerank / order.
    if settings.rerank_enabled:
        candidates = rerank_chunks(
            question,
            candidates,
            history_text=history_text,
            top_k=k,
        )
    else:
        candidates = sorted(candidates, key=lambda c: c.score, reverse=True)[:k]

    # 5. Context budget: preserve page citations and avoid enormous prompts.
    return _trim_context(candidates, settings.max_context_chars, k)


def _semantic_candidates(
    db: Session,
    user: User,
    hits: list[VectorHit],
    *,
    threshold: float,
    limit: int,
) -> list[RetrievedChunk]:
    if not hits:
        return []

    hit_ids = [h.id for h in hits]
    query = (
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.chroma_id.in_(hit_ids))
        .where(Document.status == DocumentStatus.INDEXED)
    )
    query = sql_visible(query, user)  # second layer, in PostgreSQL
    rows = db.execute(query).all()
    by_chroma = {chunk.chroma_id: (chunk, document) for chunk, document in rows}

    scored: list[RetrievedChunk] = []
    seen_chunks: set[int] = set()
    for hit in hits:  # hits already sorted desc by semantic score
        row = by_chroma.get(hit.id)
        if row is None:
            continue  # not in Postgres, not indexed, or not permitted -> drop
        chunk, document = row
        if chunk.id in seen_chunks:
            continue
        # belt-and-braces third check in Python
        if document.status != DocumentStatus.INDEXED or not can_view_document(user, document):
            continue
        if hit.score < threshold:
            continue
        seen_chunks.add(chunk.id)
        scored.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=document.id,
                document_title=document.title,
                page_number=chunk.page_number,
                text=chunk.text,
                score=round(hit.score, 6),
                access_level=document.access_level.value
                if hasattr(document.access_level, "value")
                else str(document.access_level),
                language=chunk.language,
                semantic_score=round(hit.score, 6),
            )
        )
        if len(scored) >= limit:
            break
    return scored


def _fuse(
    semantic: list[RetrievedChunk],
    lexical_rows: list[tuple[Chunk, Document, float]],
    *,
    rrf_k: int,
) -> list[RetrievedChunk]:
    """Reciprocal Rank Fusion of semantic and lexical rankings."""
    merged: dict[int, RetrievedChunk] = {c.chunk_id: c for c in semantic}
    sem_rank = {c.chunk_id: i for i, c in enumerate(sorted(semantic, key=lambda c: c.score, reverse=True))}

    lexical = []
    for chunk, document, score in lexical_rows:
        lexical.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=document.id,
                document_title=document.title,
                page_number=chunk.page_number,
                text=chunk.text,
                score=round(score, 6),
                access_level=document.access_level.value
                if hasattr(document.access_level, "value")
                else str(document.access_level),
                language=chunk.language,
                semantic_score=None,
                lexical_score=round(score, 6),
            )
        )
    lexical.sort(key=lambda c: c.lexical_score, reverse=True)
    lex_rank = {c.chunk_id: i for i, c in enumerate(lexical)}

    for candidate in lexical:
        existing = merged.get(candidate.chunk_id)
        if existing is None:
            # A pure keyword hit must be reasonably strong; otherwise exact
            # stopword noise could enter the context.
            if candidate.lexical_score >= 0.18:
                merged[candidate.chunk_id] = candidate
        else:
            existing.lexical_score = candidate.lexical_score

    for chunk_id, candidate in merged.items():
        rrf = 0.0
        if chunk_id in sem_rank:
            rrf += 1.0 / (rrf_k + sem_rank[chunk_id] + 1)
        if chunk_id in lex_rank:
            rrf += 0.8 / (rrf_k + lex_rank[chunk_id] + 1)
        candidate.fusion_score = round(rrf, 8)

    return sorted(merged.values(), key=lambda c: c.fusion_score, reverse=True)


def _trim_context(chunks: list[RetrievedChunk], max_chars: int, k: int) -> list[RetrievedChunk]:
    selected: list[RetrievedChunk] = []
    used = 0
    for chunk in chunks:
        length = len(chunk.text or "")
        if selected and used + length > max_chars:
            continue
        selected.append(chunk)
        used += length
        if len(selected) >= k:
            break
    return selected
