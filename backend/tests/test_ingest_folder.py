"""Tests for the folder bulk-ingest helpers in ``scripts/ingest_folder.py``."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from backend.database.models import DocumentType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ingest_folder.py"
_spec = importlib.util.spec_from_file_location("ingest_folder_script", SCRIPT)
assert _spec is not None and _spec.loader is not None
ingest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ingest)


def test_infer_doc_type_from_first_folder():
    assert ingest.infer_doc_type(Path("course_specifications/cs101.pdf")) == DocumentType.COURSE_SPECIFICATION
    assert ingest.infer_doc_type(Path("Regulations/law.pdf")) == DocumentType.REGULATION
    assert ingest.infer_doc_type(Path("quality-standards/q.pdf")) == DocumentType.QUALITY_STANDARD
    assert ingest.infer_doc_type(Path("program_specifications/prog.pdf")) == DocumentType.PROGRAM_SPECIFICATION
    assert ingest.infer_doc_type(Path("surveys/s.pdf")) == DocumentType.SURVEY


def test_infer_doc_type_falls_back_to_other():
    assert ingest.infer_doc_type(Path("random.pdf")) == DocumentType.OTHER
    assert ingest.infer_doc_type(Path("unknown_folder/x.pdf")) == DocumentType.OTHER


def test_clean_title_replaces_underscores():
    assert ingest.clean_title("CS305_Course_Specification") == "CS305 Course Specification"
    assert ingest.clean_title("  spaced   name ") == "spaced name"
    assert ingest.clean_title("") == "document"


def test_collect_files_keeps_pdf_and_docx_and_ignores_others(tmp_path):
    (tmp_path / "regulations").mkdir()
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "regulations" / "b.PDF").write_bytes(b"%PDF-1.4")
    (tmp_path / "regulations" / "c.DOCX").write_bytes(b"PK\x03\x04stub")
    (tmp_path / "regulations" / "notes.txt").write_text("ignore")
    (tmp_path / ".hidden.pdf").write_bytes(b"%PDF-1.4")

    files, ignored = ingest.collect_files(tmp_path, recursive=True)
    assert [f.relative_to(tmp_path).as_posix() for f in files] == ["a.pdf", "regulations/b.PDF", "regulations/c.DOCX"]
    assert ignored == 1

    top_only, _ = ingest.collect_files(tmp_path, recursive=False)
    assert [f.name for f in top_only] == ["a.pdf"]


def test_extract_docx_pages_reads_paragraphs_and_tables(tmp_path):
    import docx

    path = tmp_path / "spec.docx"
    document = docx.Document()
    document.add_heading("CS305 Course Specification", level=1)
    document.add_paragraph("The final exam weighs 40 percent of the total grade.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Assessment"
    table.cell(0, 1).text = "Weight"
    table.cell(1, 0).text = "Final exam"
    table.cell(1, 1).text = "40%"
    document.save(path)

    from backend.document_processing.extractor import document_kind, extract_document_pages

    data = path.read_bytes()
    assert document_kind("spec.docx", data) == "docx"
    pages = extract_document_pages(str(path), docx_page_chars=200)
    text = "\n".join((p.text for p in pages), )
    assert "CS305 Course Specification" in text
    assert "40 percent" in text
    assert "Final exam | 40%" in text
    assert [p.page_number for p in pages] == list(range(1, len(pages) + 1))
    assert all(p.ocr_used is False for p in pages)
