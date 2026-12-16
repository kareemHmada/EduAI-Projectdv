"""Quality schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field

from backend.database.models import EvidenceStatus


class StandardCreate(BaseModel):
    code: str | None = None
    title: str = Field(min_length=1)
    description: str | None = None
    version: str | None = None
    issuer: str | None = None
    year: int | None = None


class StandardUpdate(BaseModel):
    code: str | None = None
    title: str | None = None
    description: str | None = None
    version: str | None = None
    issuer: str | None = None
    year: int | None = None


class RequirementCreate(BaseModel):
    code: str | None = None
    text: str = Field(min_length=1)
    category: str | None = None
    order_index: int = 0


class RequirementUpdate(BaseModel):
    code: str | None = None
    text: str | None = None
    category: str | None = None
    order_index: int | None = None


class EvidenceCreate(BaseModel):
    document_id: int | None = None
    chunk_id: int | None = None
    page_number: int | None = None
    snippet: str = ""
    note: str | None = None
    status: EvidenceStatus = EvidenceStatus.SUGGESTED


class EvidenceUpdate(BaseModel):
    snippet: str | None = None
    note: str | None = None
    status: EvidenceStatus | None = None
    page_number: int | None = None
    document_id: int | None = None
    chunk_id: int | None = None


class SuggestEvidenceRequest(BaseModel):
    top_k: int | None = Field(default=None, ge=1, le=20)
    persist: bool = True
