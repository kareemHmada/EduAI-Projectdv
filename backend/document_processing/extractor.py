"""Text extraction: PDF (PyMuPDF + OCR fallback) and Word .docx (python-docx).

PDF pages are extracted one by one so page numbers stay correct. A page with
almost no text (< `ocr_min_chars`) is probably a scan -> Tesseract OCR
(`ara+eng`); OCR degrades gracefully if the binary/language data is missing.

Word documents have no fixed pages, so text is split into logical pages at
explicit page breaks and at a `page_chars` character budget. Page numbers for
.docx are therefore approximate (they are still stable for a given file).
"""
from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from pathlib import Path

try:  # PyMuPDF 2.x renamed the package; support both
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

from backend.document_processing.cleaning import clean_text

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF"
DOCX_MAGIC = b"PK\x03\x04"  # DOCX is a ZIP container
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"

SUPPORTED_SUFFIXES = {".pdf": PDF_MIME, ".docx": DOCX_MIME}
DEFAULT_DOCX_PAGE_CHARS = 3000


@dataclass
class ExtractedPage:
    page_number: int  # 1-based
    text: str
    ocr_used: bool


def is_pdf_bytes(data: bytes) -> bool:
    """Check magic bytes (not just the file extension / content-type)."""
    return data[:5].lstrip()[:4] == PDF_MAGIC or data[:4] == PDF_MAGIC


def is_docx_bytes(data: bytes) -> bool:
    """A .docx is a ZIP archive; check the magic bytes."""
    return data[:4] == DOCX_MAGIC


def document_kind(filename: str, data: bytes) -> str | None:
    """Return "pdf"/"docx" only when both the suffix and magic bytes agree."""
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".pdf" and is_pdf_bytes(data):
        return "pdf"
    if suffix == ".docx" and is_docx_bytes(data):
        return "docx"
    return None


def mime_type_for_kind(kind: str | None) -> str:
    if kind == "docx":
        return DOCX_MIME
    return PDF_MIME


def mime_type_for_filename(filename: str) -> str:
    return SUPPORTED_SUFFIXES.get(Path(filename or "").suffix.lower(), PDF_MIME)


def extract_document_pages(
    path: str,
    *,
    ocr_lang: str = "ara+eng",
    ocr_min_chars: int = 40,
    ocr_dpi: int = 300,
    enable_ocr: bool = True,
    docx_page_chars: int = DEFAULT_DOCX_PAGE_CHARS,
) -> list[ExtractedPage]:
    """Dispatch to the PDF or DOCX extractor based on the file suffix."""
    suffix = Path(path).suffix.lower()
    if suffix == ".docx":
        return extract_docx_pages(path, page_chars=docx_page_chars)
    if suffix == ".pdf":
        return extract_pdf_pages(
            path,
            ocr_lang=ocr_lang,
            ocr_min_chars=ocr_min_chars,
            ocr_dpi=ocr_dpi,
            enable_ocr=enable_ocr,
        )
    raise ValueError(f"Unsupported document type: {suffix or '(no suffix)'}. Use PDF or DOCX.")


def extract_pdf_pages(
    pdf_path: str,
    ocr_lang: str = "ara+eng",
    ocr_min_chars: int = 40,
    ocr_dpi: int = 300,
    enable_ocr: bool = True,
) -> list[ExtractedPage]:
    pages: list[ExtractedPage] = []
    with fitz.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            raw = page.get_text("text") or ""
            text = clean_text(raw)
            ocr_used = False
            if enable_ocr and len(text) < ocr_min_chars:
                ocr_text = _ocr_page(page, lang=ocr_lang, dpi=ocr_dpi)
                if len(ocr_text) >= len(text):
                    text = ocr_text or text
                    ocr_used = bool(ocr_text)
            pages.append(ExtractedPage(page_number=i, text=text, ocr_used=ocr_used))
    return pages


def extract_docx_pages(docx_path: str, *, page_chars: int = DEFAULT_DOCX_PAGE_CHARS) -> list[ExtractedPage]:
    """Extract paragraphs and tables in document order into logical pages."""
    try:
        import docx  # python-docx
    except ImportError as exc:  # pragma: no cover - dependency is in requirements
        raise RuntimeError("python-docx is not installed; cannot read .docx files") from exc

    try:
        document = docx.Document(docx_path)
    except Exception as exc:
        raise ValueError(f"Could not open Word document: {exc}") from exc

    page_chars = max(200, int(page_chars))
    pages: list[str] = []
    current: list[str] = []
    current_chars = 0

    def flush() -> None:
        nonlocal current, current_chars
        text = clean_text("\n".join(current))
        if text:
            pages.append(text)
        current = []
        current_chars = 0

    for block in _iter_docx_blocks(document):
        if isinstance(block, _DocxTable):
            text = block.text
        else:
            text = clean_text(block.text or "")
        if text:
            current.append(text)
            current_chars += len(text)
        if _block_has_page_break(block) or current_chars >= page_chars:
            flush()

    flush()
    if not pages:
        pages = [""]
    return [ExtractedPage(page_number=i, text=text, ocr_used=False) for i, text in enumerate(pages, start=1)]


class _DocxTable:
    """Small wrapper so tables and paragraphs share a common interface."""

    def __init__(self, table):
        self._element = table._element
        self.text = _table_text(table)


def _iter_docx_blocks(document):
    """Yield paragraphs and tables in body order (python-docx only exposes them separately)."""
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield _DocxTable(Table(child, document))


def _table_text(table) -> str:
    lines: list[str] = []
    for row in table.rows:
        cells: list[str] = []
        seen: set[int] = set()
        for cell in row.cells:
            key = id(cell._tc)
            if key in seen:  # merged cells repeat on the same row
                continue
            seen.add(key)
            text = " ".join(clean_text(p.text or "") for p in cell.paragraphs).strip()
            if text:
                cells.append(text)
        if cells:
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _block_has_page_break(block) -> bool:
    """True when the paragraph/table contains an explicit page break."""
    from docx.oxml.ns import qn

    element = getattr(block, "_element", None)
    if element is None:
        element = getattr(block, "element", None)
    if element is None:
        return False
    for br in element.findall(".//" + qn("w:br")):
        if br.get(qn("w:type")) == "page":
            return True
    return bool(element.findall(".//" + qn("w:lastRenderedPageBreak")))


def _ocr_page(page, lang: str, dpi: int) -> str:
    """Render page -> image -> Tesseract. Returns '' on any failure."""
    try:
        import pytesseract
        from PIL import Image

        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix)
        image = Image.open(io.BytesIO(pix.tobytes("png")))
        try:
            raw = pytesseract.image_to_string(image, lang=lang)
        except pytesseract.TesseractError:
            # e.g. language data missing -> retry with English only
            raw = pytesseract.image_to_string(image, lang="eng")
        return clean_text(raw)
    except Exception as exc:  # tesseract binary missing, PIL issue, ...
        logger.warning("OCR fallback unavailable on page %s: %s", page.number + 1, exc)
        return ""


def pdf_page_count(pdf_path: str) -> int:
    with fitz.open(pdf_path) as doc:
        return doc.page_count
