"""Build an EmbeddingProvider from settings."""
from __future__ import annotations

from backend.config import Settings, get_settings
from backend.embeddings.base import EmbeddingProvider
from backend.embeddings.bge_m3 import BGEM3Embedding
from backend.embeddings.hashing import HashingEmbedding


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    settings = settings or get_settings()
    provider = settings.embedding_provider.lower()
    if provider in ("hashing", "hash", "test"):
        return HashingEmbedding()
    if provider in ("bge-m3", "bge_m3", "bgem3", "sentence-transformers"):
        return BGEM3Embedding(model_name=settings.embedding_model)
    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {settings.embedding_provider}")
