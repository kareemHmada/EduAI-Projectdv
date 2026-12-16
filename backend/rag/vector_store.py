"""Vector storage abstraction. ChromaDB (persistent) + in-memory fallback.

Chroma stores vectors + light metadata; PostgreSQL keeps the same chunk text
(linked by `chroma_id`). Upserts mean re-indexing never creates duplicates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Protocol

from backend.config import Settings, get_settings

# Metadata stored per chunk in Chroma.
METADATA_KEYS = (
    "document_id",
    "chunk_id",
    "page_number",
    "access_level",
    "faculty_id",
    "department_id",
    "language",
    "status",
    "university_id",
    "doc_type",
)


@dataclass
class VectorRecord:
    id: str
    embedding: list[float]
    document: str
    metadata: dict[str, Any]


@dataclass
class VectorHit:
    id: str
    score: float  # cosine similarity (1 - distance)
    metadata: dict[str, Any]
    document: str | None = None


class VectorStore(Protocol):
    def upsert(self, records: list[VectorRecord]) -> None: ...
    def query(self, embedding: list[float], where: dict | None, n_results: int) -> list[VectorHit]: ...
    def delete_document(self, document_id: int) -> None: ...
    def delete_ids(self, ids: list[str]) -> None: ...


def _clean_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    """Chroma requires scalar, non-null metadata values."""
    out: dict[str, Any] = {}
    for key in METADATA_KEYS:
        value = meta.get(key)
        if value is None:
            value = "" if key in ("faculty_id", "department_id", "language", "access_level", "status", "doc_type", "university_id") else -1
        if isinstance(value, bool):
            value = int(value)
        out[key] = value
    return out


class ChromaVectorStore:
    def __init__(self, persist_dir: str, collection_name: str):
        import chromadb  # lazy import

        self.client = chromadb.PersistentClient(path=persist_dir)
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        self.collection.upsert(
            ids=[r.id for r in records],
            embeddings=[r.embedding for r in records],
            documents=[r.document for r in records],
            metadatas=[_clean_metadata(r.metadata) for r in records],
        )

    def query(self, embedding: list[float], where: dict | None, n_results: int) -> list[VectorHit]:
        if n_results <= 0:
            return []
        res = self.collection.query(
            query_embeddings=[embedding],
            n_results=n_results,
            where=where or None,
            include=["metadatas", "documents", "distances"],
        )
        ids = (res.get("ids") or [[]])[0]
        metadatas = (res.get("metadatas") or [[]])[0]
        documents = (res.get("documents") or [[]])[0]
        distances = (res.get("distances") or [[]])[0]
        hits: list[VectorHit] = []
        for i, cid in enumerate(ids):
            dist = distances[i] if i < len(distances) and distances[i] is not None else 1.0
            score = 1.0 - float(dist)  # cosine space
            hits.append(
                VectorHit(
                    id=cid,
                    score=score,
                    metadata=metadatas[i] if i < len(metadatas) and metadatas[i] else {},
                    document=documents[i] if i < len(documents) else None,
                )
            )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits

    def delete_document(self, document_id: int) -> None:
        self.collection.delete(where={"document_id": {"$eq": document_id}})

    def delete_ids(self, ids: list[str]) -> None:
        if ids:
            self.collection.delete(ids=ids)


class InMemoryVectorStore:
    """Non-persistent store implementing the same protocol (tests / VECTOR_STORE=memory)."""

    def __init__(self):
        self.records: dict[str, VectorRecord] = {}

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a)) or 1.0
        nb = math.sqrt(sum(y * y for y in b)) or 1.0
        return dot / (na * nb)

    @staticmethod
    def _match(meta: dict, where: dict | None) -> bool:
        if not where:
            return True
        if "$and" in where:
            return all(InMemoryVectorStore._match(meta, w) for w in where["$and"])
        if "$or" in where:
            return any(InMemoryVectorStore._match(meta, w) for w in where["$or"])
        for key, cond in where.items():
            if key.startswith("$"):
                continue
            value = meta.get(key)
            if isinstance(cond, dict):
                for op, operand in cond.items():
                    if op == "$eq" and value != operand:
                        return False
                    if op == "$ne" and value == operand:
                        return False
                    if op == "$in" and value not in operand:
                        return False
                    if op == "$nin" and value in operand:
                        return False
                    if op == "$gt" and not (value is not None and value > operand):
                        return False
                    if op == "$gte" and not (value is not None and value >= operand):
                        return False
                    if op == "$lt" and not (value is not None and value < operand):
                        return False
                    if op == "$lte" and not (value is not None and value <= operand):
                        return False
            elif value != cond:
                return False
        return True

    def upsert(self, records: list[VectorRecord]) -> None:
        for r in records:
            self.records[r.id] = r

    def query(self, embedding: list[float], where: dict | None, n_results: int) -> list[VectorHit]:
        scored = []
        for r in self.records.values():
            meta = _clean_metadata(r.metadata)
            if not self._match(meta, where):
                continue
            scored.append(VectorHit(id=r.id, score=self._cosine(embedding, r.embedding), metadata=meta, document=r.document))
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:n_results]

    def delete_document(self, document_id: int) -> None:
        self.records = {k: v for k, v in self.records.items() if v.metadata.get("document_id") != document_id}

    def delete_ids(self, ids: list[str]) -> None:
        for i in ids:
            self.records.pop(i, None)


def get_vector_store(settings: Settings | None = None) -> VectorStore:
    settings = settings or get_settings()
    if settings.vector_store.lower() in ("memory", "inmemory", "test"):
        return InMemoryVectorStore()
    return ChromaVectorStore(
        persist_dir=str(settings.resolve(settings.chroma_dir)),
        collection_name=settings.chroma_collection,
    )
