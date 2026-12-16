"""Secure retrieval tests (Step 6 + Step 10 access-control)."""
from __future__ import annotations

from backend.database.models import (
    AccessLevel,
    Chunk,
    Document,
    DocumentStatus,
    RoleName,
)
from backend.embeddings.hashing import HashingEmbedding
from backend.rag.retrieval import FETCH_MULTIPLIER, retrieve
from backend.rag.vector_store import InMemoryVectorStore, VectorRecord
from backend.tests.conftest import make_user

EMB = HashingEmbedding()


def _index_doc(db, store, *, title, text, access_level, faculty_id=None, department_id=None, status=DocumentStatus.INDEXED, sha):
    info = db._test  # type: ignore[attr-defined]
    doc = Document(
        title=title,
        sha256=sha,
        original_filename=f"{title}.pdf",
        stored_filename=f"{title}.pdf",
        storage_path=f"/tmp/{title}.pdf",
        access_level=access_level,
        status=status,
        university_id=info["university"].id,
        faculty_id=faculty_id,
        department_id=department_id,
    )
    db.add(doc)
    db.flush()
    chunk = Chunk(document_id=doc.id, page_number=1, chunk_index=0, text=text, char_count=len(text), language="en", chroma_id=f"c-{doc.id}", meta={})
    db.add(chunk)
    db.commit()
    emb = EMB.embed_documents([text])[0]
    store.upsert(
        [
            VectorRecord(
                id=chunk.chroma_id,
                embedding=emb,
                document=text,
                metadata={
                    "document_id": doc.id,
                    "chunk_id": chunk.id,
                    "page_number": 1,
                    "access_level": access_level.value,
                    "faculty_id": faculty_id,
                    "department_id": department_id,
                    "university_id": info["university"].id,
                    "language": "en",
                    "status": status.value,
                    "doc_type": "other",
                },
            )
        ]
    )
    return doc, chunk


def test_fetch_3x_and_top_k_and_threshold(db, settings):
    store = InMemoryVectorStore()
    user = make_user(db, RoleName.ADMIN, "admin@x")
    text = "graduation requirements minimum credit hours university regulations"
    for i in range(20):
        _index_doc(db, store, title=f"doc{i}", text=text, access_level=AccessLevel.PUBLIC, sha=f"{i:064d}")
    hits = retrieve(db, user, "graduation requirements", store=store, embeddings=EMB, settings=settings, top_k=5)
    assert len(hits) == 5  # top_k kept
    assert FETCH_MULTIPLIER == 3
    # sorted by score desc
    assert hits == sorted(hits, key=lambda h: h.score, reverse=True)


def test_threshold_drops_low_similarity(db, settings):
    store = InMemoryVectorStore()
    user = make_user(db, RoleName.ADMIN, "admin@x")
    _index_doc(db, store, title="relevant", text="graduation requirements credit hours", access_level=AccessLevel.PUBLIC, sha="a" * 64)
    _index_doc(db, store, title="noise", text="zzzzz completely unrelated qqqq xyzzy", access_level=AccessLevel.PUBLIC, sha="b" * 64)
    hits = retrieve(db, user, "graduation requirements", store=store, embeddings=EMB, settings=settings, min_relevance=0.35)
    assert all(h.score >= 0.35 for h in hits)
    assert any(h.document_title == "relevant" for h in hits)


def test_permission_applied_twice_student_never_sees_quality(db, settings):
    store = InMemoryVectorStore()
    info = db._test  # type: ignore[attr-defined]
    student = make_user(db, RoleName.STUDENT, "s@x", faculty_id=info["faculty"].id, department_id=info["department"].id)
    text = "accreditation standards evidence requirements quality assurance framework"
    _index_doc(db, store, title="quality-only", text=text, access_level=AccessLevel.QUALITY, sha="a" * 64)
    _index_doc(db, store, title="restricted", text=text, access_level=AccessLevel.RESTRICTED, sha="b" * 64)
    _index_doc(db, store, title="public", text=text, access_level=AccessLevel.PUBLIC, sha="c" * 64)
    hits = retrieve(db, student, "quality standards evidence", store=store, embeddings=EMB, settings=settings)
    titles = {h.document_title for h in hits}
    assert "quality-only" not in titles
    assert "restricted" not in titles
    assert "public" in titles


def test_permission_applied_twice_even_if_chroma_leaks(db, settings):
    """If the vector store WRONGLY returns a restricted chunk, the PostgreSQL
    second layer must drop it."""
    store = InMemoryVectorStore()
    student = make_user(db, RoleName.STUDENT, "s@x")
    text = "top secret restricted accreditation evidence"
    doc, chunk = _index_doc(db, store, title="restricted", text=text, access_level=AccessLevel.RESTRICTED, sha="a" * 64)
    # sabotage: inject a record into the store with metadata claiming it's public
    store.upsert(
        [VectorRecord(id=chunk.chroma_id, embedding=EMB.embed_documents([text])[0], document=text,
                      metadata={"document_id": doc.id, "chunk_id": chunk.id, "page_number": 1, "access_level": "public",
                                "faculty_id": "", "department_id": "", "university_id": doc.university_id, "language": "en",
                                "status": "indexed", "doc_type": "other"})]
    )
    hits = retrieve(db, student, "restricted evidence", store=store, embeddings=EMB, settings=settings)
    assert hits == []  # PostgreSQL re-check wins


def test_only_indexed_documents_are_used(db, settings):
    store = InMemoryVectorStore()
    user = make_user(db, RoleName.ADMIN, "admin@x")
    _index_doc(db, store, title="processing", text="graduation requirements", access_level=AccessLevel.PUBLIC, status=DocumentStatus.PROCESSING, sha="a" * 64)
    hits = retrieve(db, user, "graduation requirements", store=store, embeddings=EMB, settings=settings)
    assert hits == []


def test_no_chunks_returns_empty(db, settings):
    store = InMemoryVectorStore()
    user = make_user(db, RoleName.ADMIN, "admin@x")
    assert retrieve(db, user, "anything", store=store, embeddings=EMB, settings=settings) == []
