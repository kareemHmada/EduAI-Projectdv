"""Single-page chat UI served by the API (no build step, no external CDN)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter(tags=["meta"], include_in_schema=False)

FRONTEND_INDEX = Path(__file__).resolve().parent.parent.parent / "frontend" / "index.html"


@router.get("/app", include_in_schema=False)
def chat_ui() -> FileResponse:
    """Serve the Arabic/English chat interface (OTP login + cited answers)."""
    return FileResponse(FRONTEND_INDEX, media_type="text/html")
