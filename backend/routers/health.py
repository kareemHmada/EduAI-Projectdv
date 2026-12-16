"""Health + root info."""
from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(tags=["meta"])


@router.get("/")
def root(request: Request):
    return {
        "app": request.app.title,
        "ui": "/app",
        "docs": "/docs",
        "openapi": "/openapi.json",
        "message": "Smart University Quality Assistant — API-first RAG backend. Ask in Arabic or English.",
    }


@router.get("/health")
def health(request: Request):
    return {
        "status": "ok",
        "vector_store": type(request.app.state.vector_store).__name__,
        "embeddings": request.app.state.embeddings.name,
    }
