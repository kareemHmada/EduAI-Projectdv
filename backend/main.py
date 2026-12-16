"""FastAPI application factory."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import Settings, get_settings
from backend.database.init_db import init_db
from backend.database.session import init_engine
from backend.embeddings.base import EmbeddingProvider
from backend.embeddings.factory import get_embedding_provider
from backend.rag.vector_store import VectorStore, get_vector_store
from backend.routers import attachments, auth, chat, compliance, documents, health, quality, ui

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app(
    settings: Settings | None = None,
    *,
    vector_store: VectorStore | None = None,
    embeddings: EmbeddingProvider | None = None,
    create_tables: bool = True,
) -> FastAPI:
    settings = settings or get_settings()

    app = FastAPI(
        title=settings.app_name,
        description=(
            "API-first RAG backend for a university knowledge base. Upload PDFs, ask in Arabic or "
            "English, get answers grounded in permitted documents with citations [document, page]. "
            "Passwordless OTP auth + RBAC. Swagger at /docs."
        ),
        version="1.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    init_engine(settings)
    if create_tables:
        init_db(settings)

    app.state.vector_store = vector_store or get_vector_store(settings)
    app.state.embeddings = embeddings or get_embedding_provider(settings)
    app.state.settings = settings

    app.include_router(health.router)
    app.include_router(ui.router)
    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(attachments.router)
    app.include_router(chat.router)
    app.include_router(quality.router)
    app.include_router(compliance.router)

    return app


app = create_app()
