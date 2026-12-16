"""Chat service tests (Step 8)."""
from __future__ import annotations

import pytest

from backend.chat.service import ConversationAccessDenied, ConversationNotFound, ask
from backend.database.models import AccessLevel, Message, MessageSource, RoleName
from backend.embeddings.hashing import HashingEmbedding
from backend.rag.prompts import NOT_ENOUGH_INFO
from backend.rag.vector_store import InMemoryVectorStore, VectorRecord
from backend.services.document_service import process_document
from backend.tests.conftest import make_user
from backend.database.models import Document

EMB = HashingEmbedding()


def _seed_document(db, store, tmp_path, settings, text_lines, title="Test Regs", access_level=AccessLevel.PUBLIC, sha="a" * 64):
    import fitz

    pdf_path = tmp_path / f"{title}.pdf"
    doc_pdf = fitz.open()
    page = doc_pdf.new_page()
    page.insert_text((72, 72), "\n".join(text_lines))
    doc_pdf.save(str(pdf_path))
    doc_pdf.close()

    info = db._test  # type: ignore[attr-defined]
    user = make_user(db, RoleName.ADMIN, f"admin-{sha[:6]}@x")
    d = Document(
        title=title, sha256=sha, original_filename=f"{title}.pdf", stored_filename=f"{title}.pdf",
        storage_path=str(pdf_path), access_level=access_level, university_id=info["university"].id, created_by=user.id,
    )
    db.add(d)
    db.commit()
    process_document(db, d.id, store=store, embeddings=EMB, settings=settings)
    return d


def test_ask_full_flow_saves_messages_and_sources(db, settings, tmp_path):
    store = InMemoryVectorStore()
    doc = _seed_document(
        db, store, tmp_path, settings,
        ["The minimum graduation requirement is 120 credit hours.",
         "Students must complete all mandatory courses with a passing grade."],
    )
    user = make_user(db, RoleName.STUDENT, "student@x")

    conv, result, saved = ask(db, user, "What is the minimum graduation requirement?", conversation_id=None, store=store, embeddings=EMB, settings=settings)

    assert conv.user_id == user.id
    assert result.retrieved >= 1
    # user message + assistant message saved
    roles = sorted(m.role.value for m in saved)
    assert roles == ["assistant", "user"]
    # MessageSource rows persisted
    sources = db.query(MessageSource).all()
    assert sources and sources[0].document_id == doc.id and sources[0].page_number == 1
    assert sources[0].document_title == doc.title
    # assistant message links sources
    assistant = [m for m in saved if m.role.value == "assistant"][0]
    msgs = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.id).all()
    assert len(msgs) == 2
    src_rows = db.query(MessageSource).filter(MessageSource.message_id == assistant.id).all()
    assert src_rows


def test_history_is_loaded(db, settings, tmp_path):
    store = InMemoryVectorStore()
    _seed_document(db, store, tmp_path, settings, ["Attendance policy: students must attend 75 percent of lectures."], title="Policy", sha="b" * 64)
    user = make_user(db, RoleName.STUDENT, "student@x")
    conv, _, _ = ask(db, user, "What is the attendance policy?", conversation_id=None, store=store, embeddings=EMB, settings=settings)
    conv2, result2, _ = ask(db, user, "How much must I attend?", conversation_id=conv.id, store=store, embeddings=EMB, settings=settings)
    assert conv2.id == conv.id
    # prior turns were loaded into history; conversation has 4 messages now
    n = db.query(Message).filter(Message.conversation_id == conv.id).count()
    assert n == 4


def test_no_relevant_chunks_llm_not_called(db, settings, tmp_path):
    store = InMemoryVectorStore()  # empty knowledge base
    user = make_user(db, RoleName.STUDENT, "student@x")
    _, result, _ = ask(db, user, "What is the meaning of life?", conversation_id=None, store=store, embeddings=EMB, settings=settings)
    assert result.answer == NOT_ENOUGH_INFO
    assert result.llm_called is False
    assert result.not_enough_information is True
    assert result.sources == []


def test_conversation_ownership_enforced(db, settings, tmp_path):
    store = InMemoryVectorStore()
    owner = make_user(db, RoleName.STUDENT, "owner@x")
    intruder = make_user(db, RoleName.STUDENT, "intruder@x")
    conv, _, _ = ask(db, owner, "hello", conversation_id=None, store=store, embeddings=EMB, settings=settings)
    with pytest.raises(ConversationAccessDenied):
        ask(db, intruder, "hi", conversation_id=conv.id, store=store, embeddings=EMB, settings=settings)
    with pytest.raises(ConversationNotFound):
        ask(db, owner, "hi", conversation_id=99999, store=store, embeddings=EMB, settings=settings)
