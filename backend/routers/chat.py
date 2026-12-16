"""Chat routes (Step 8) + session-style aliases for the mobile/spec API."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import get_current_user
from backend.chat.service import (
    ConversationAccessDenied,
    ConversationNotFound,
    ask,
    ask_stream,
    get_owned_conversation,
)
from backend.database.models import Conversation, Message, User
from backend.database.session import get_db
from backend.schemas.chat import (
    AskRequest,
    AskResponse,
    ConversationOut,
    MessageOut,
    MessageSourceOut,
    SessionCreateRequest,
    SessionMessageRequest,
    SessionPatchRequest,
    SourceOut,
)

router = APIRouter(tags=["chat"])


@router.post("/chat/ask", response_model=AskResponse)
def chat_ask(
    payload: AskRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Ask a question in Arabic or English. Answer is grounded + cited; permissions enforced."""
    settings = request.app.state.settings
    try:
        conversation, result, saved = ask(
            db,
            user,
            payload.question,
            conversation_id=payload.conversation_id,
            store=request.app.state.vector_store,
            embeddings=request.app.state.embeddings,
            settings=settings,
            top_k=payload.top_k,
        )
    except ConversationNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    except ConversationAccessDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc))

    assistant = saved[-1]
    return _ask_response(conversation, assistant, result)


def _ask_response(conversation: Conversation, assistant: Message, result) -> AskResponse:
    return AskResponse(
        conversation_id=conversation.id,
        message_id=assistant.id,
        answer=result.answer,
        sources=[SourceOut(**vars(s)) for s in result.sources],
        retrieved=result.retrieved,
        llm_called=result.llm_called,
        llm=result.llm,
        not_enough_information=result.not_enough_information,
        citations_valid=result.citations_valid,
        invalid_citations=result.invalid_citations,
        grounded=result.grounded,
        warning=result.warning,
    )


@router.post("/chat/ask/stream")
def chat_ask_stream(
    payload: AskRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Stream the answer as Server-Sent Events.

    Events: `start` (conversation_id), `sources` (retrieved sources), `delta`
    (answer text fragment), `done` (persisted answer + citations), `error`.
    The JSON endpoint remains available for clients that cannot stream.
    """
    settings = request.app.state.settings
    if not settings.streaming_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Streaming is disabled")

    # Validate ownership before starting the stream so 404/403 are proper HTTP
    # responses rather than errors inside a 200 response.
    if payload.conversation_id is not None:
        try:
            get_owned_conversation(db, user, payload.conversation_id)
        except ConversationNotFound as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
        except ConversationAccessDenied as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc))

    def events():
        for event in ask_stream(
            user.id,
            payload.question,
            conversation_id=payload.conversation_id,
            store=request.app.state.vector_store,
            embeddings=request.app.state.embeddings,
            settings=settings,
            top_k=payload.top_k,
        ):
            payload_text = json.dumps(event["data"], ensure_ascii=False)
            yield f"event: {event['event']}\ndata: {payload_text}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    conv = Conversation(user_id=user.id, title="")
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationOut.model_validate(conv)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()))
    return [ConversationOut.model_validate(c) for c in rows]


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        conv = get_owned_conversation(db, user, conversation_id)
    except ConversationNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    except ConversationAccessDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    return ConversationOut.model_validate(conv)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def get_messages(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        conv = get_owned_conversation(db, user, conversation_id)
    except ConversationNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    except ConversationAccessDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    msgs = db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at, Message.id)
    )
    out = []
    for m in msgs:
        meta = m.meta or {}
        out.append(
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                created_at=m.created_at,
                sources=[MessageSourceOut.model_validate(s) for s in m.sources],
                not_enough_information=bool(meta.get("not_enough_information", False)),
                grounded=bool(meta.get("grounded", True)),
                warning=meta.get("warning"),
            )
        )
    return out


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Delete an owned conversation (messages and sources cascade)."""
    try:
        conv = get_owned_conversation(db, user, conversation_id)
    except ConversationNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    except ConversationAccessDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    db.delete(conv)
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Spec-compatible /chat/sessions aliases (mobile README)
# ---------------------------------------------------------------------------


def _new_conversation(db: Session, user: User, title: str | None = None) -> Conversation:
    conv = Conversation(user_id=user.id, title=(title or "").strip())
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


@router.post("/chat/sessions", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreateRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return ConversationOut.model_validate(_new_conversation(db, user, payload.title if payload else None))


@router.get("/chat/sessions", response_model=list[ConversationOut])
def list_sessions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return list_conversations(db, user)


@router.get("/chat/sessions/{session_id}", response_model=ConversationOut)
def get_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_conversation(session_id, db, user)


@router.post("/chat/sessions/{session_id}/messages", response_model=AskResponse)
def post_session_message(
    session_id: int,
    payload: SessionMessageRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    question = (payload.question or payload.content or "").strip()
    if not question:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Provide 'question' or 'content'.")
    return chat_ask(AskRequest(question=question, conversation_id=session_id, top_k=payload.top_k), request, db, user)


@router.patch("/chat/sessions/{session_id}", response_model=ConversationOut)
def patch_session(
    session_id: int,
    payload: SessionPatchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        conv = get_owned_conversation(db, user, session_id)
    except ConversationNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    except ConversationAccessDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    conv.title = payload.title.strip()
    db.commit()
    db.refresh(conv)
    return ConversationOut.model_validate(conv)


@router.delete("/chat/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        conv = get_owned_conversation(db, user, session_id)
    except ConversationNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    except ConversationAccessDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    db.delete(conv)
    db.commit()
    return None
