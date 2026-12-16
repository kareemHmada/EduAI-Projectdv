"""Document schemas."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from backend.database.models import AccessLevel, DocumentStatus, DocumentType


class DocumentOut(BaseModel):
    id: int
    title: str
    doc_type: DocumentType
    year: int | None = None
    language: str
    university_id: int | None = None
    faculty_id: int | None = None
    department_id: int | None = None
    access_level: AccessLevel
    status: DocumentStatus
    original_filename: str
    page_count: int
    chunk_count: int
    mime_type: str
    size_bytes: int
    created_at: datetime
    indexed_at: datetime | None = None

    model_config = {"from_attributes": True}


class DocumentPageOut(BaseModel):
    id: int
    page_number: int
    text: str
    char_count: int
    language: str
    ocr_used: bool

    model_config = {"from_attributes": True}


class ChunkOut(BaseModel):
    id: int
    page_number: int
    chunk_index: int
    text: str
    char_count: int
    language: str
    chroma_id: str

    model_config = {"from_attributes": True}


class UploadResponse(BaseModel):
    document: DocumentOut
    message: str
