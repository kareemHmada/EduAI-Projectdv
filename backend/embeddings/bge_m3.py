"""BGE-M3 multilingual embeddings (Arabic + English) via sentence-transformers.

Model `BAAI/bge-m3`, 1024-dim, normalized vectors. Weights are downloaded from
Hugging Face on first use. The question is embedded with the SAME model as the
chunks.
"""
from __future__ import annotations


class BGEM3Embedding:
    name = "bge-m3"
    dimension = 1024

    def __init__(self, model_name: str = "BAAI/bge-m3"):
        self.model_name = model_name
        self._model = None  # lazy: importing torch is expensive

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        vectors = model.encode(list(texts), normalize_embeddings=True, show_progress_bar=False)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        model = self._load()
        vector = model.encode([text], normalize_embeddings=True, show_progress_bar=False)[0]
        return vector.tolist()
