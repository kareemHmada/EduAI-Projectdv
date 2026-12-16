"""Bulk-ingest a folder of PDF/Word files into the university knowledge base.

Put your reference files under ``data/`` (the folder is created for you), then
run one command. Every PDF or .docx file is stored, its text is extracted,
chunked, embedded, and marked ``indexed`` so the chat/retrieval pipeline can use
it immediately.

Safe to re-run: a file already in the database (same SHA-256) is skipped.
Use ``--force`` to re-index existing files (e.g. after changing chunk settings).

Layout (first folder decides ``doc_type``; unknown folders -> ``other``):

    data/
      regulations/              -> regulation
      program_specifications/   -> program_specification
      course_specifications/    -> course_specification
      course_reports/           -> course_report
      quality_standards/        -> quality_standard
      surveys/                  -> survey
      other/                    -> other

Examples
--------
    python scripts/ingest_folder.py                 # scan ./data, index new PDFs
    python scripts/ingest_folder.py --dry-run       # show what would happen
    python scripts/ingest_folder.py --force         # re-index files already stored
    python scripts/ingest_folder.py --root D:/refs  # different folder
    python scripts/ingest_folder.py --doc-type regulation --access-level faculty

PDF and Word (.docx) only: other files are ignored.
Run it while the API server is stopped or idle; Chroma/SQLite writes are sequential.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from backend.config import get_settings  # noqa: E402
from backend.database.init_db import init_db  # noqa: E402
from backend.database.models import (  # noqa: E402
    AccessLevel,
    Document,
    DocumentStatus,
    DocumentType,
    User,
)
from backend.database.seed import seed  # noqa: E402
from backend.database.session import get_session_factory, init_engine  # noqa: E402
from backend.document_processing.extractor import document_kind, mime_type_for_kind  # noqa: E402
from backend.embeddings.base import EmbeddingProvider  # noqa: E402
from backend.embeddings.factory import get_embedding_provider  # noqa: E402
from backend.rag.vector_store import VectorStore, get_vector_store  # noqa: E402
from backend.services.document_service import (  # noqa: E402
    process_document,
    sha256_bytes,
    store_upload,
)

FOLDER_TYPES: dict[str, DocumentType] = {
    "regulation": DocumentType.REGULATION,
    "regulations": DocumentType.REGULATION,
    "laws": DocumentType.REGULATION,
    "program": DocumentType.PROGRAM_SPECIFICATION,
    "programs": DocumentType.PROGRAM_SPECIFICATION,
    "program_specification": DocumentType.PROGRAM_SPECIFICATION,
    "program_specifications": DocumentType.PROGRAM_SPECIFICATION,
    "course": DocumentType.COURSE_SPECIFICATION,
    "courses": DocumentType.COURSE_SPECIFICATION,
    "course_specification": DocumentType.COURSE_SPECIFICATION,
    "course_specifications": DocumentType.COURSE_SPECIFICATION,
    "course_report": DocumentType.COURSE_REPORT,
    "course_reports": DocumentType.COURSE_REPORT,
    "report": DocumentType.COURSE_REPORT,
    "reports": DocumentType.COURSE_REPORT,
    "quality": DocumentType.QUALITY_STANDARD,
    "quality_standard": DocumentType.QUALITY_STANDARD,
    "quality_standards": DocumentType.QUALITY_STANDARD,
    "standard": DocumentType.QUALITY_STANDARD,
    "standards": DocumentType.QUALITY_STANDARD,
    "survey": DocumentType.SURVEY,
    "surveys": DocumentType.SURVEY,
    "other": DocumentType.OTHER,
}


def infer_doc_type(relative_path: Path) -> DocumentType:
    """Map the first folder under the scan root to a DocumentType."""
    if len(relative_path.parts) < 2:
        return DocumentType.OTHER
    key = relative_path.parts[0].strip().lower().replace("-", "_").replace(" ", "_")
    return FOLDER_TYPES.get(key, DocumentType.OTHER)


def clean_title(stem: str) -> str:
    title = " ".join(stem.replace("_", " ").split())
    return title or "document"


def collect_files(root: Path, recursive: bool) -> tuple[list[Path], int]:
    """Return supported files (PDF/DOCX) sorted by path, plus the number of ignored files."""
    iterator = root.rglob("*") if recursive else root.glob("*")
    files: list[Path] = []
    ignored = 0
    for path in iterator:
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() in (".pdf", ".docx"):
            files.append(path)
        else:
            ignored += 1
    return sorted(files, key=lambda p: str(p).lower()), ignored


def _admin(db, settings) -> User | None:
    email = (settings.admin_email or "").strip().lower()
    return db.scalar(select(User).where(User.email == email))


def _index_one(
    db,
    *,
    path: Path,
    doc_type: DocumentType,
    access_level: AccessLevel,
    year: int | None,
    settings,
    store: VectorStore | None,
    embeddings: EmbeddingProvider | None,
    admin: User | None,
    in_place: bool,
    existing: Document | None,
) -> Document:
    """Index one PDF (new document, or re-index an existing one)."""
    data = path.read_bytes()
    assert store is not None and embeddings is not None and admin is not None

    if existing is not None:
        doc = existing
    else:
        kind = document_kind(path.name, data)
        if kind is None:
            raise ValueError("only PDF and Word (.docx) files are supported")
        if in_place:
            stored_name, stored_path = path.name, path
        else:
            stored_name, stored_path = store_upload(data, settings.resolve(settings.upload_dir), path.name)
        doc = Document(
            title=clean_title(path.stem),
            doc_type=doc_type,
            year=year,
            university_id=admin.university_id,
            faculty_id=admin.faculty_id,
            department_id=admin.department_id,
            access_level=access_level,
            sha256=sha256_bytes(data),
            original_filename=path.name,
            stored_filename=stored_name,
            storage_path=str(stored_path),
            mime_type=mime_type_for_kind(kind),
            size_bytes=len(data),
            created_by=admin.id,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

    process_document(db, doc.id, store=store, embeddings=embeddings, settings=settings)
    db.refresh(doc)
    return doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bulk-ingest PDF/Word files from a folder into the knowledge base.")
    parser.add_argument("--root", default="data", help="Folder to scan (default: ./data).")
    parser.add_argument("--doc-type", choices=[t.value for t in DocumentType], default=None,
                        help="Force one document type instead of inferring it from the sub-folder.")
    parser.add_argument("--access-level", choices=[a.value for a in AccessLevel], default=AccessLevel.PUBLIC.value,
                        help="Access level for new documents (default: public).")
    parser.add_argument("--year", type=int, default=None, help="Optional year stored on every new document.")
    parser.add_argument("--no-recursive", action="store_true", help="Scan only the top level of --root.")
    parser.add_argument("--force", action="store_true", help="Re-index files that already exist (same SHA-256).")
    parser.add_argument("--dry-run", action="store_true", help="Show the plan without writing anything.")
    parser.add_argument("--in-place", action="store_true",
                        help="Index files where they are instead of copying them to UPLOAD_DIR.")
    args = parser.parse_args(argv)

    settings = get_settings()
    root = Path(args.root)
    if not root.is_absolute():
        root = ROOT / root
    root = root.resolve()

    if not root.is_dir():
        print(f"ERROR: folder not found: {root}")
        print("Create it (or pass --root) and put PDF or Word (.docx) files inside.")
        return 2

    files, ignored = collect_files(root, recursive=not args.no_recursive)
    print(f"Scanning: {root}")
    print(f"Found: {len(files)} supported file(s) (PDF/DOCX), {ignored} other file(s) ignored")
    if not files:
        print("Nothing to do. Add PDF or Word files to the folder and run again.")
        return 0

    forced_type = DocumentType(args.doc_type) if args.doc_type else None
    access_level = AccessLevel(args.access_level)
    if args.year is not None and not (1900 <= args.year <= 2100):
        print("ERROR: --year must be between 1900 and 2100")
        return 2

    init_engine(settings)
    init_db(settings)
    db = get_session_factory()()
    admin = _admin(db, settings)

    if args.dry_run:
        for path in files:
            rel = path.relative_to(root)
            data = path.read_bytes()
            sha = sha256_bytes(data)
            existing = db.scalar(select(Document).where(Document.sha256 == sha))
            doc_type = forced_type or infer_doc_type(rel)
            retry_failed = existing is not None and existing.status == DocumentStatus.FAILED
            if existing is not None and not args.force and not retry_failed:
                print(f"SKIP  {rel}  (already document {existing.id}: {existing.title})")
            elif existing is not None:
                label = "RETRY" if retry_failed and not args.force else "REDO"
                print(f"{label}  {rel}  (document {existing.id}: {existing.title}) -> {doc_type.value}")
            else:
                print(f"NEW   {rel}  -> {doc_type.value}, title={clean_title(path.stem)!r}")
        db.close()
        print("Dry run: nothing was written.")
        return 0

    if admin is None:
        print(f"Admin {settings.admin_email!r} not found; seeding roles/demo admin ...")
        db.close()
        seed()
        db = get_session_factory()()
        admin = _admin(db, settings)
    if admin is None:
        print("ERROR: no admin user available to own the documents.")
        db.close()
        return 2

    print("Loading embeddings ...")
    embeddings = get_embedding_provider(settings)
    store = get_vector_store(settings)

    indexed = reindexed = skipped = failed = 0
    try:
        for path in files:
            rel = path.relative_to(root)
            data = path.read_bytes()
            sha = sha256_bytes(data)
            existing = db.scalar(select(Document).where(Document.sha256 == sha))
            doc_type = forced_type or infer_doc_type(rel)
            retry_failed = existing is not None and existing.status == DocumentStatus.FAILED

            if existing is not None and not args.force and not retry_failed:
                print(f"SKIP  {rel}  (already document {existing.id}: {existing.title})")
                skipped += 1
                continue

            kind = document_kind(path.name, data)
            if kind is None:
                print(f"FAIL  {rel}  (not a valid PDF or Word .docx)")
                failed += 1
                continue
            if len(data) > settings.max_upload_bytes:
                print(f"FAIL  {rel}  (larger than {settings.max_upload_mb} MB)")
                failed += 1
                continue

            try:
                doc = _index_one(
                    db,
                    path=path,
                    doc_type=doc_type,
                    access_level=access_level,
                    year=args.year,
                    settings=settings,
                    store=store,
                    embeddings=embeddings,
                    admin=admin,
                    in_place=args.in_place,
                    existing=existing if (args.force or retry_failed) else None,
                )
                if existing is not None:
                    reindexed += 1
                    print(f"REDO  {rel}  -> document {doc.id}, {doc.page_count} pages, {doc.chunk_count} chunks")
                else:
                    indexed += 1
                    print(f"OK    {rel}  -> document {doc.id}, {doc.page_count} pages, {doc.chunk_count} chunks")
            except Exception as exc:  # keep going; the failed document is recorded as failed
                db.rollback()
                failed += 1
                print(f"FAIL  {rel}  ({exc})")
    finally:
        db.close()

    print("-" * 60)
    print(f"New: {indexed} | Re-indexed: {reindexed} | Skipped: {skipped} | Failed: {failed}")
    print("Ask about the new documents in the chat UI: /app (or POST /chat/ask).")
    return 1 if failed else 0


if __name__ == "__main__":
    try:  # Windows consoles may default to a legacy codepage; Arabic titles stay readable.
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
