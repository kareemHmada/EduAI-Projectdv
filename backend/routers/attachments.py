from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import get_current_user
from backend.database.models import Attachment, User
from backend.database.session import get_db

router = APIRouter(prefix="/attachments", tags=["attachments"])

ALLOWED = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def _safe_name(name: str) -> str:
    name = Path(name or "attachment").name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "attachment"
    return name[:120]


class AttachmentOut(BaseModel):
    id: int
    filename: str
    mime_type: str
    size_bytes: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


@router.post("/upload", response_model=AttachmentOut, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    request: Request,
    file: UploadFile = File(...),
    conversation_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    settings = request.app.state.settings
    data = await file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File exceeds {settings.max_upload_mb} MB limit")

    ctype = (file.content_type or "").lower().strip()
    suffix = ALLOWED.get(ctype)
    if suffix is None:
        # allow by filename as a fallback for some clients
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in {".pdf", ".jpg", ".jpeg", ".png", ".webp"}:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Allowed: PDF, JPG, JPEG, PNG, WEBP")
        if not ctype:
            ctype = "application/pdf" if suffix == ".pdf" else "image/jpeg"

    storage_dir = Path("storage/attachments")
    storage_dir.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}_{_safe_name(file.filename or ('attachment' + suffix))}"
    path = storage_dir / stored
    path.write_bytes(data)

    row = Attachment(
        user_id=user.id,
        conversation_id=conversation_id,
        filename=file.filename or stored,
        stored_filename=stored,
        storage_path=str(path),
        mime_type=ctype,
        size_bytes=len(data),
        status="uploaded",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return AttachmentOut.model_validate(row)


@router.get("/{attachment_id}", response_model=AttachmentOut)
def get_attachment(attachment_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(Attachment, attachment_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found")
    return AttachmentOut.model_validate(row)


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(attachment_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(Attachment, attachment_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found")
    path = Path(row.storage_path)
    db.delete(row)
    db.commit()
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass
    return None
