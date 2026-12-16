"""Chat schemas."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from backend.database.models import MessageRole


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class SourceOut(BaseModel):
    index: int
    chunk_id: int
    document_id: int
    document_title: str
    page_number: int
    score: float
    snippet: str
    cited: bool


class AskResponse(BaseModel):
    conversation_id: int
    message_id: int
    answer: str
    sources: list[SourceOut]
    retrieved: int
    llm_called: bool
    llm: str
    not_enough_information: bool
    citations_valid: bool = True
    invalid_citations: list[int] = []
    grounded: bool = True
    warning: str | None = None


class MessageSourceOut(BaseModel):
    chunk_id: int | None
    document_id: int | None
    document_title: str
    page_number: int | None
    score: float
    cited: bool
    snippet: str
    source_index: int

    model_config = {"from_attributes": True}


class MessageOut(BaseModel):
    id: int
    role: MessageRole
    content: str
    created_at: datetime
    sources: list[MessageSourceOut] = []
    not_enough_information: bool = False
    grounded: bool = True
    warning: str | None = None

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class SessionPatchRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SessionMessageRequest(BaseModel):
    """Compatibility payload for /chat/sessions/{id}/messages."""

    content: str | None = Field(default=None, min_length=1, max_length=4000)
    question: str | None = Field(default=None, min_length=1, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=20)
