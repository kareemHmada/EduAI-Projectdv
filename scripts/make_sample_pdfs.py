"""Generate sample Arabic + English PDFs for a smoke test.

English pages are written with PyMuPDF. Arabic needs a browser/HTML engine:
PyMuPDF's font embedding does not produce an extractable Arabic text layer on
all builds (it can yield "?" or dots), so Arabic pages are rendered through
headless Chrome/Edge, which writes a correct Unicode text layer.

Run:  python scripts/make_sample_pdfs.py    (outputs samples/*.pdf)

If neither Chrome nor Edge is installed, set BROWSER_PATH to a Chromium-based
browser executable, or replace samples/university_regulations_ar.pdf with a
real Arabic PDF.
"""
from __future__ import annotations

import html
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

OUT = Path(__file__).resolve().parent.parent / "samples"

EN_PAGES = [
    "Demo University Regulations\n\nChapter 1: General provisions. These regulations govern admission, registration, examinations, and graduation for all students.",
    "Article 12: Graduation requirements. The minimum graduation requirement is 120 credit hours. Students must complete all mandatory courses with a passing grade.",
    "Article 15: Attendance. Students must attend at least 75 percent of lectures in each course to be eligible for the final exam.",
]
AR_PAGES = [
    "اللائحة الجامعية - جامعة تجريبية\n\nالمادة الأولى: أحكام عامة. تنظم هذه اللائحة القبول والتسجيل والامتحانات والتخرج لجميع الطلاب.",
    "المادة الثانية عشرة: متطلبات التخرج. الحد الأدنى للتخرج هو 120 ساعة معتمدة. يجب على الطالب إنجاز جميع المقررات الإجبارية بنجاح.",
    "المادة الخامسة عشرة: الحضور. يجب على الطالب حضور 75 بالمئة على الأقل من المحاضرات ليكون مؤهلاً للامتحان النهائي.",
]


def make_pdf(path: Path, pages: list[str]) -> None:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontname="helv", fontsize=11)
    doc.save(str(path))
    doc.close()


def _find_browser() -> str | None:
    candidates = [
        os.environ.get("BROWSER_PATH"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("microsoft-edge"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def make_arabic_pdf(path: Path, pages: list[str]) -> None:
    browser = _find_browser()
    if browser is None:
        raise RuntimeError(
            "Arabic sample generation needs headless Chrome/Edge (or set BROWSER_PATH). "
            "Alternatively, put a real Arabic PDF at samples/university_regulations_ar.pdf."
        )

    body = []
    for i, text in enumerate(pages):
        blocks = "".join(f"<p>{html.escape(line)}</p>" for line in text.splitlines() if line.strip())
        style = "page-break-after: always;" if i < len(pages) - 1 else ""
        body.append(f'<section style="{style}">{blocks}</section>')

    document = (
        '<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
        '<style>body{font-family:Arial,"Segoe UI",sans-serif;font-size:14pt;line-height:1.8;margin:2cm}'
        "p{margin:0 0 .8em 0}</style></head><body>"
        + "".join(body)
        + "</body></html>"
    )

    with tempfile.TemporaryDirectory(prefix="sample_pdf_") as tmp:
        tmp_path = Path(tmp)
        html_file = tmp_path / "arabic.html"
        html_file.write_text(document, encoding="utf-8")
        profile = tmp_path / "profile"
        url = html_file.resolve().as_uri()
        path = path.resolve()
        result = subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={profile}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={path}",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if not path.exists():
            raise RuntimeError(
                f"Browser failed to create {path} (exit {result.returncode}): "
                f"{(result.stderr or result.stdout)[-500:]}"
            )


def main() -> None:
    OUT.mkdir(exist_ok=True)
    make_pdf(OUT / "university_regulations_en.pdf", EN_PAGES)
    make_arabic_pdf(OUT / "university_regulations_ar.pdf", AR_PAGES)
    print(f"Wrote sample PDFs to {OUT}")


if __name__ == "__main__":
    main()
