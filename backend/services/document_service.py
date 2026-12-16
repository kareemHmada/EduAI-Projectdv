"""Document ingestion pipeline (Step 4 + Step 5).

Upload -> extract text (+OCR) -> clean -> detect language -> chunk ->
embed -> store (Chroma + Postgres) -> status=indexed. Only indexed documents
are used in answers. Upserts mean re-indexing does not create duplicates.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
from pathlib import Path

from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.database.models import Chunk, Document, DocumentPage, DocumentStatus, utcnow
from backend.document_processing.chunking import chunk_page
from backend.document_processing.cleaning import clean_text
from backend.document_processing.extractor import SUPPORTED_SUFFIXES, extract_document_pages
from backend.document_processing.language import detect_language
from backend.embeddings.base import EmbeddingProvider
from backend.rag.vector_store import VectorRecord, VectorStore

logger = logging.getLogger(__name__)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def store_upload(data: bytes, upload_dir: Path, original_filename: str) -> tuple[str, Path]:
    """Random server-side filename; keep only the sanitized suffix. Returns (stored_name, path)."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(original_filename or "").suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError("Unsupported file type: only PDF and Word (.docx) are accepted")
    stored = f"{secrets.token_hex(16)}{suffix}"
    path = upload_dir / stored
    path.write_bytes(data)
    return stored, path


def process_document(
    db: Session,
    document_id: int,
    *,
    store: VectorStore,
    embeddings: EmbeddingProvider,
    settings: Settings | None = None,
) -> Document:
    """Run extraction + chunking + embedding + indexing for one document."""
    settings = settings or get_settings()
    doc = db.get(Document, document_id)
    if doc is None:
        raise ValueError(f"Document {document_id} not found")

    doc.status = DocumentStatus.PROCESSING
    doc.error_message = None
    db.commit()

    try:
        # --- extract page by page (+OCR fallback for scanned PDFs) ---------
        pages = extract_document_pages(
            doc.storage_path,
            ocr_lang=settings.ocr_lang,
            ocr_min_chars=settings.ocr_min_chars,
            ocr_dpi=settings.ocr_dpi,
            enable_ocr=True,
            docx_page_chars=settings.docx_page_chars,
        )
        doc.page_count = len(pages)

        # --- clear previous pages/chunks (idempotent re-indexing) ----------
        for old_chunk in list(doc.chunks):
            db.delete(old_chunk)
        for old_page in list(doc.pages):
            db.delete(old_page)
        db.flush()
        try:
            store.delete_document(doc.id)
        except Exception as exc:  # pragma: no cover - store cleanup is best-effort
            logger.warning("vector store cleanup failed for doc %s: %s", doc.id, exc)

        # --- clean + language per page, store DocumentPage -----------------
        page_langs: list[str] = []
        for page in pages:
            text = clean_text(page.text)
            lang = detect_language(text)
            page_langs.append(lang)
            db.add(
                DocumentPage(
                    document_id=doc.id,
                    page_number=page.page_number,
                    text=text,
                    char_count=len(text),
                    language=lang,
                    ocr_used=page.ocr_used,
                )
            )

        # --- chunk per page (chunks never cross page boundaries) -----------
        chunk_rows: list[Chunk] = []
        for page in pages:
            text = clean_text(page.text)
            if not text:
                continue
            page_chunks = chunk_page(
                text,
                page_number=page.page_number,
                chunk_size=settings.chunk_size,
                overlap=settings.chunk_overlap,
            )
            page_lang = detect_language(text)
            for pc in page_chunks:
                chroma_id = f"doc{doc.id}-p{pc['page_number']}-c{pc['chunk_index']}"
                chunk_rows.append(
                    Chunk(
                        document_id=doc.id,
                        page_number=pc["page_number"],
                        chunk_index=pc["chunk_index"],
                        text=pc["text"],
                        char_count=len(pc["text"]),
                        language=page_lang,
                        chroma_id=chroma_id,
                        meta={},
                    )
                )
        for c in chunk_rows:
            db.add(c)
        db.flush()  # assign chunk ids

        # --- document-level language ---------------------------------------
        doc.language = detect_language(" ".join(p.text for p in pages)) if pages else "unknown"

        # --- embed + upsert into vector store ------------------------------
        texts = [c.text for c in chunk_rows]
        vectors = embeddings.embed_documents(texts) if texts else []
        records = [
            VectorRecord(
                id=c.chroma_id,
                embedding=vec,
                document=c.text,
                metadata={
                    "document_id": doc.id,
                    "chunk_id": c.id,
                    "page_number": c.page_number,
                    "access_level": _level_value(doc.access_level),
                    "faculty_id": doc.faculty_id,
                    "department_id": doc.department_id,
                    "university_id": doc.university_id,
                    "language": c.language,
                    "status": DocumentStatus.INDEXED.value,
                    "doc_type": _level_value(doc.doc_type),
                },
            )
            for c, vec in zip(chunk_rows, vectors)
        ]
        store.upsert(records)

        doc.chunk_count = len(chunk_rows)
        doc.status = DocumentStatus.INDEXED
        doc.indexed_at = utcnow()
        db.commit()
        return doc

    except Exception as exc:
        db.rollback()
        doc = db.get(Document, document_id)
        if doc is not None:
            doc.status = DocumentStatus.FAILED
            doc.error_message = str(exc)[:1000]
            db.commit()
        raise


def _level_value(value) -> str:
    return value.value if hasattr(value, "value") else str(value)
