"""Embedding provider interface."""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    name: str
    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of documents/chunks."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a query. Same model + space as documents."""
        ...
