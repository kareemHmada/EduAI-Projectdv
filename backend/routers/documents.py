"""Document routes (Step 4): upload PDF (+ingestion), list, inspect, re-index, delete.

Permission-filtered everywhere; permissions are enforced again inside retrieval.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import get_current_user, require_admin, require_uploader
from backend.authentication.permissions import can_view_document, is_admin, sql_visible
from backend.config import get_settings
from backend.database.models import (
    AccessLevel,
    Document,
    DocumentType,
    User,
)
from backend.database.session import get_db
from backend.document_processing.extractor import document_kind, mime_type_for_kind
from backend.embeddings.base import EmbeddingProvider
from backend.rag.vector_store import VectorStore
from backend.schemas.document import ChunkOut, DocumentOut, DocumentPageOut, UploadResponse
from backend.services.document_service import process_document, sha256_bytes, store_upload

router = APIRouter(prefix="/documents", tags=["documents"])


def _store(request: Request) -> VectorStore:
    return request.app.state.vector_store


def _embeddings(request: Request) -> EmbeddingProvider:
    return request.app.state.embeddings


def _visible_document_or_404(db: Session, user: User, document_id: int) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or not can_view_document(user, doc):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


@router.post("", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    doc_type: DocumentType = Form(default=DocumentType.OTHER),
    year: int | None = Form(default=None),
    access_level: AccessLevel = Form(default=AccessLevel.PUBLIC),
    faculty_id: int | None = Form(default=None),
    department_id: int | None = Form(default=None),
    university_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_uploader),
):
    """Upload a PDF or Word (.docx). Magic-byte check, size limit, SHA-256 dedup, random filename.

    Any authenticated user can upload (permission enforced by require_uploader).
    """
    settings = request.app.state.settings

    data = await file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File exceeds {settings.max_upload_mb} MB limit"
        )
    # Check both the extension and the magic bytes (a renamed file is rejected).
    kind = document_kind(file.filename or "", data)
    if kind is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "PDF or Word (.docx) only: check that the file extension matches its contents",
        )

    sha = sha256_bytes(data)
    existing = db.scalar(select(Document).where(Document.sha256 == sha))
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Duplicate document (sha256 match with document {existing.id})")

    # Quality officers/admins can upload anything; instructors inherit own faculty/department if unset.
    if access_level == AccessLevel.RESTRICTED and not is_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admin can set restricted access level")

    upload_dir = settings.resolve(settings.upload_dir)
    fallback_name = "document.docx" if kind == "docx" else "document.pdf"
    stored_name, path = store_upload(data, upload_dir, file.filename or fallback_name)

    doc = Document(
        title=(title or (file.filename or "document").rsplit(".", 1)[0]).strip() or "document",
        doc_type=doc_type,
        year=year,
        university_id=university_id if university_id is not None else user.university_id,
        faculty_id=faculty_id if faculty_id is not None else user.faculty_id,
        department_id=department_id if department_id is not None else user.department_id,
        access_level=access_level,
        sha256=sha,
        original_filename=file.filename or stored_name,
        stored_filename=stored_name,
        storage_path=str(path),
        mime_type=mime_type_for_kind(kind),
        size_bytes=len(data),
        created_by=user.id,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    try:
        process_document(db, doc.id, store=_store(request), embeddings=_embeddings(request), settings=settings)
    except Exception as exc:
        # document kept with status=failed; caller can fix + POST /documents/{id}/reindex
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Document stored but indexing failed: {exc}")

    db.refresh(doc)
    return UploadResponse(document=DocumentOut.model_validate(doc), message="Document uploaded and indexed.")


def _list_documents(db: Session, user: User, limit: int = 100, offset: int = 0) -> list[DocumentOut]:
    q = sql_visible(select(Document), user).order_by(Document.id.desc()).limit(limit).offset(offset)
    return [DocumentOut.model_validate(d) for d in db.scalars(q)]


@router.get("", response_model=list[DocumentOut])
def list_documents(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    limit: int = 100,
    offset: int = 0,
):
    """List documents visible to the caller (permission-filtered)."""
    return _list_documents(db, user, limit=limit, offset=offset)


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document_spec_alias(
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    doc_type: DocumentType = Form(default=DocumentType.OTHER),
    year: int | None = Form(default=None),
    access_level: AccessLevel = Form(default=AccessLevel.PUBLIC),
    faculty_id: int | None = Form(default=None),
    department_id: int | None = Form(default=None),
    university_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_uploader),
):
    """Spec-compatible alias for POST /documents."""
    return await upload_document(request, file, title, doc_type, year, access_level, faculty_id, department_id, university_id, db, user)


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return DocumentOut.model_validate(_visible_document_or_404(db, user, document_id))


@router.get("/{document_id}/pages", response_model=list[DocumentPageOut])
def get_document_pages(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = _visible_document_or_404(db, user, document_id)
    return [DocumentPageOut.model_validate(p) for p in sorted(doc.pages, key=lambda p: p.page_number)]


@router.get("/{document_id}/chunks", response_model=list[ChunkOut])
def get_document_chunks(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = _visible_document_or_404(db, user, document_id)
    return [
        ChunkOut.model_validate(c)
        for c in sorted(doc.chunks, key=lambda c: (c.page_number, c.chunk_index))
    ]

@router.get("/{document_id}/status")
def document_status(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = _visible_document_or_404(db, user, document_id)
    return {
        "id": doc.id,
        "title": doc.title,
        "status": doc.status,
        "error_message": doc.error_message,
        "page_count": doc.page_count,
        "chunk_count": doc.chunk_count,
    }


@router.post("/{document_id}/reindex", response_model=DocumentOut)
def reindex_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_uploader),
):
    """Re-run ingestion. Upserts — re-indexing does not create duplicates."""
    doc = _visible_document_or_404(db, user, document_id)
    if not (is_admin(user) or doc.created_by == user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the uploader or admin can re-index")
    process_document(db, doc.id, store=_store(request), embeddings=_embeddings(request), settings=request.app.state.settings)
    db.refresh(doc)
    return DocumentOut.model_validate(doc)




@router.post("/{document_id}/reprocess", response_model=DocumentOut)
def reprocess_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_uploader),
):
    """Spec-compatible alias for POST /documents/{id}/reindex."""
    return reindex_document(document_id, request, db, user)

@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = _visible_document_or_404(db, user, document_id)
    if not (is_admin(user) or doc.created_by == user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the uploader or admin can delete")
    try:
        _store(request).delete_document(doc.id)
    except Exception:
        pass
    db.delete(doc)
    db.commit()
    return None
