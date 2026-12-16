"""Question-answering flow: ownership -> history -> retrieval -> answer -> persist.

Both the classic JSON endpoint and the SSE streaming endpoint share this
module, so citations, permissions and persistence behave identically.
"""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.permissions import can_manage_quality
from backend.compliance import questions as compliance_questions
from backend.compliance import service as compliance_service
from backend.config import Settings, get_settings
from backend.database.models import Conversation, Message, MessageRole, MessageSource, User, utcnow
from backend.database.session import get_session_factory
from backend.document_processing.language import detect_language
from backend.embeddings.base import EmbeddingProvider
from backend.rag.answer import AnswerResult, PreparedAnswer, answer_question, finalize_answer, prepare_answer
from backend.rag.llm import LLM
from backend.rag.vector_store import VectorStore


class ConversationNotFound(Exception):
    pass


class ConversationAccessDenied(Exception):
    pass


def ask(
    db: Session,
    user: User,
    question: str,
    *,
    conversation_id: int | None,
    store: VectorStore,
    embeddings: EmbeddingProvider,
    settings: Settings | None = None,
    llm: LLM | None = None,
    top_k: int | None = None,
) -> tuple[Conversation, AnswerResult, list[Message]]:
    settings = settings or get_settings()
    conversation = _conversation_for(db, user, question, conversation_id)
    history = _load_history(db, conversation.id, settings)

    result = _compliance_answer(db, user, question, settings)
    if result is None:
        result = answer_question(
            db,
            user,
            question,
            store=store,
            embeddings=embeddings,
            settings=settings,
            llm=llm,
            history_text=history,
            top_k=top_k,
        )

    saved = _persist_answer(db, conversation, question, result)
    return conversation, result, saved


def ask_stream(
    user_id: int,
    question: str,
    *,
    conversation_id: int | None,
    store: VectorStore,
    embeddings: EmbeddingProvider,
    settings: Settings | None = None,
    llm: LLM | None = None,
    top_k: int | None = None,
) -> Iterator[dict]:
    """Yield SSE-ready events: start, sources, delta, done, error.

    A fresh database session is owned by this generator so the stream remains
    valid after the request dependency is released.
    """
    settings = settings or get_settings()
    db = get_session_factory()()
    try:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            yield _event("error", {"message": "User not found or inactive."})
            return

        try:
            conversation = _conversation_for(db, user, question, conversation_id)
            history = _load_history(db, conversation.id, settings)
        except ConversationNotFound as exc:
            yield _event("error", {"message": str(exc), "status": 404})
            return
        except ConversationAccessDenied as exc:
            yield _event("error", {"message": str(exc), "status": 403})
            return

        yield _event("start", {"conversation_id": conversation.id})

        compliance_result = _compliance_answer(db, user, question, settings)
        if compliance_result is not None:
            yield _event("delta", {"text": compliance_result.answer})
            saved = _persist_answer(db, conversation, question, compliance_result)
            yield _event("done", _done_payload(conversation, saved[-1], compliance_result))
            return

        prepared = prepare_answer(
            db,
            user,
            question,
            store=store,
            embeddings=embeddings,
            settings=settings,
            llm=llm,
            history_text=history,
            top_k=top_k,
        )

        if isinstance(prepared, AnswerResult):
            yield _event("delta", {"text": prepared.answer})
            saved = _persist_answer(db, conversation, question, prepared)
            yield _event("done", _done_payload(conversation, saved[-1], prepared))
            return

        yield _event("sources", {"sources": [vars(s) for s in prepared.sources]})
        chunks: list[str] = []
        try:
            for delta in prepared.llm.complete_stream(
                prepared.messages,
                temperature=settings.llm_temperature,
            ):
                if not delta:
                    continue
                chunks.append(delta)
                yield _event("delta", {"text": delta})
        except Exception as exc:  # LLM unavailable -> persist a truthful fallback
            fallback = AnswerResult(
                answer=f"answer generation is unavailable: the language model could not be reached ({exc}). "
                "Relevant sources are attached.",
                sources=prepared.sources,
                retrieved=len(prepared.chunks),
                llm_called=True,
                llm=getattr(prepared.llm, "name", "unknown"),
                language_hint=prepared.language_hint,
                citations_valid=False,
                grounded=False,
                warning="The language model could not be reached. Only the retrieved sources are available.",
            )
            saved = _persist_answer(db, conversation, question, fallback)
            yield _event("error", {"message": "The language model stream failed."})
            yield _event("done", _done_payload(conversation, saved[-1], fallback))
            return

        result = finalize_answer("".join(chunks), prepared)
        saved = _persist_answer(db, conversation, question, result)
        yield _event("done", _done_payload(conversation, saved[-1], result))
    finally:
        db.close()


def _event(name: str, data: dict) -> dict:
    return {"event": name, "data": data}


def _done_payload(conversation: Conversation, assistant: Message, result: AnswerResult) -> dict:
    return {
        "conversation_id": conversation.id,
        "message_id": assistant.id,
        "answer": result.answer,
        "sources": [vars(s) for s in result.sources],
        "retrieved": result.retrieved,
        "llm_called": result.llm_called,
        "llm": result.llm,
        "not_enough_information": result.not_enough_information,
        "citations_valid": result.citations_valid,
        "invalid_citations": result.invalid_citations,
        "grounded": result.grounded,
        "warning": result.warning,
    }


def _conversation_for(
    db: Session,
    user: User,
    question: str,
    conversation_id: int | None,
) -> Conversation:
    if conversation_id is not None:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None:
            raise ConversationNotFound(f"Conversation {conversation_id} not found")
        if conversation.user_id != user.id:  # ownership check
            raise ConversationAccessDenied("Conversation does not belong to you")
        return conversation

    conversation = Conversation(user_id=user.id, title=question.strip()[:120] or "Conversation")
    db.add(conversation)
    db.flush()
    return conversation


def _load_history(db: Session, conversation_id: int, settings: Settings) -> str:
    history = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(settings.history_limit)
        )
    )
    history.reverse()
    lines = [f"{m.role.value}: {_truncate(m.content, 1000)}" for m in history]
    text = "\n".join(lines)
    budget = max(500, settings.history_char_budget)
    return text[-budget:] if len(text) > budget else text


def _compliance_answer(
    db: Session,
    user: User,
    question: str,
    settings: Settings,
) -> AnswerResult | None:
    """Structured compliance questions go to the deterministic engine."""
    if not (can_manage_quality(user) and compliance_questions.is_compliance_question(question)):
        return None

    language = "en" if detect_language(question) == "en" else "ar"
    try:
        program = compliance_service.resolve_program(db, question)
        evaluation = compliance_service.evaluate_program(
            db,
            program.id,
            user_id=user.id,
            settings=settings,
            persist=True,
        )
        metric = None if compliance_questions.wants_overall(question) else compliance_questions.detect_metric(question)
        return AnswerResult(
            answer=compliance_service.format_answer(evaluation, metric=metric, language=language),
            sources=[],
            retrieved=0,
            llm_called=False,
            llm="compliance-engine",
            language_hint=language,
            not_enough_information=False,
            citations_valid=True,
            grounded=True,
        )
    except ValueError:
        message = (
            "No program data has been added yet. Add a program and its courses, instructors and "
            "student cohorts first (POST /programs or import a CSV/XLSX)."
            if language == "en"
            else "لم تُضف بيانات برنامج بعد. أضف البرنامج ومقرراته وأعضاء هيئة التدريس وبيانات الطلاب أولًا "
            "(POST /programs أو استورد ملف CSV/XLSX)."
        )
        return AnswerResult(
            answer=message,
            sources=[],
            retrieved=0,
            llm_called=False,
            llm="compliance-engine",
            language_hint=language,
            not_enough_information=True,
            citations_valid=True,
            grounded=True,
        )


def _persist_answer(
    db: Session,
    conversation: Conversation,
    question: str,
    result: AnswerResult,
) -> list[Message]:
    user_msg = Message(conversation_id=conversation.id, role=MessageRole.USER, content=question)
    db.add(user_msg)
    db.flush()

    assistant_msg = Message(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content=result.answer,
        meta={
            "llm": result.llm,
            "llm_called": result.llm_called,
            "retrieved": result.retrieved,
            "not_enough_information": result.not_enough_information,
            "citations_valid": result.citations_valid,
            "invalid_citations": result.invalid_citations,
            "grounded": result.grounded,
            "warning": result.warning,
        },
    )
    db.add(assistant_msg)
    db.flush()

    for source in result.sources:
        db.add(
            MessageSource(
                message_id=assistant_msg.id,
                chunk_id=source.chunk_id,
                document_id=source.document_id,
                document_title=source.document_title,
                page_number=source.page_number,
                score=source.score,
                cited=source.cited,
                snippet=source.snippet,
                source_index=source.index,
            )
        )

    conversation.updated_at = utcnow()
    db.commit()
    return [user_msg, assistant_msg]


def _truncate(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def get_owned_conversation(db: Session, user: User, conversation_id: int) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise ConversationNotFound(f"Conversation {conversation_id} not found")
    if conversation.user_id != user.id:
        raise ConversationAccessDenied("Conversation does not belong to you")
    return conversation
