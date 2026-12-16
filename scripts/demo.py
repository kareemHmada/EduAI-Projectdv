"""End-to-end smoke test without a server, no network, no LLM key.

Offline mode: hashing embeddings + in-memory vector store + extractive LLM.
Run:  python scripts/demo.py
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.config import Settings  # noqa: E402
from backend.embeddings.hashing import HashingEmbedding  # noqa: E402
from backend.rag.vector_store import InMemoryVectorStore  # noqa: E402

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz


def main() -> None:
    from backend.chat.service import ask
    from backend.database.models import Role, RoleName, University, User
    from backend.database.session import get_session_factory, init_engine
    from backend.database.init_db import init_db
    from backend.services.document_service import process_document
    from backend.database.models import Document, AccessLevel

    settings = Settings(
        secret_key="demo-secret", environment="development",
        database_url=f"sqlite:///{ROOT / 'demo.db'}",
        embedding_provider="hashing", vector_store="memory", llm_provider="extractive",
        upload_dir=str(ROOT / "uploads"),
    )
    init_engine(settings)
    init_db(settings)
    db = get_session_factory()()

    role = Role(name=RoleName.ADMIN)
    db.add(role)
    db.flush()
    uni = University(name="Demo University", code="DEMO")
    db.add(uni)
    db.flush()
    admin = User(email="admin@university.example", name="Admin", role=role, role_id=role.id, university_id=uni.id, is_active=True)
    db.add(admin)
    db.commit()

    # build a 2-page PDF
    tmp = ROOT / "uploads" / "_demo.pdf"
    tmp.parent.mkdir(exist_ok=True)
    pdf = fitz.open()
    p1 = pdf.new_page(); p1.insert_text((72, 72), "Article 12: Graduation requirements. The minimum graduation requirement is 120 credit hours.")
    p2 = pdf.new_page(); p2.insert_text((72, 72), "Article 15: Attendance. Students must attend at least 75 percent of lectures for the final exam.")
    pdf.save(str(tmp)); pdf.close()

    store = InMemoryVectorStore()
    emb = HashingEmbedding()
    doc = Document(title="University Regulations", sha256="0" * 64, original_filename="reg.pdf", stored_filename="reg.pdf",
                   storage_path=str(tmp), access_level=AccessLevel.PUBLIC, university_id=uni.id, created_by=admin.id)
    db.add(doc); db.commit()
    process_document(db, doc.id, store=store, embeddings=emb, settings=settings)

    for question in ["What is the minimum graduation requirement?", "كم ساعة معتمدة مطلوبة للتخرج؟", "What is the tuition refund policy?"]:
        _, result, _ = ask(db, admin, question, conversation_id=None, store=store, embeddings=emb, settings=settings)
        print("\nQ:", question)
        print("A:", result.answer)
        print("sources:", [(s.document_title, s.page_number, s.cited) for s in result.sources])

    db.close()


if __name__ == "__main__":
    main()
