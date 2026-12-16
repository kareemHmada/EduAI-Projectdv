"""Deterministic NON-SEMANTIC hashing embedding.

OFFLINE TESTING / DEVELOPMENT FALLBACK ONLY. This is *not* a semantic model:
similarity reflects shared vocabulary, not meaning, and quality is far below
BGE-M3. Use `EMBEDDING_PROVIDER=bge-m3` for anything real. Having this provider
lets the full pipeline (upload -> chunk -> embed -> store -> retrieve -> answer)
run without downloading model weights or any network access.
"""
from __future__ import annotations

import hashlib
import math
import re

_TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)


class HashingEmbedding:
    name = "hashing"
    dimension = 384

    def __init__(self, dimension: int = 384):
        self.dimension = dimension

    def _tokens(self, text: str) -> list[str]:
        return [t.lower() for t in _TOKEN.findall(text)]

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        for tok in self._tokens(text):
            h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest(), "little")
            idx = h % self.dimension
            sign = 1.0 if (h >> 63) & 1 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)
