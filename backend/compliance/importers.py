"""Import structured program data from CSV / Excel, with Arabic+English headers.

Supported kinds:
- ``program``      one row: program metadata
- ``courses``      rows of courses
- ``instructors``  rows of teaching staff
- ``students``     rows of student cohorts

Re-importing the same file is idempotent: courses match by code/title,
instructors by name, cohorts by academic year.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import DegreeLevel, Instructor, Program, ProgramCourse, StudentCohort

SUPPORTED_EXTENSIONS = (".csv", ".xlsx", ".xlsm")

KIND_COLUMNS: dict[str, dict[str, tuple[str, ...]]] = {
    "program": {
        "name": ("name", "program", "program name", "title", "اسم البرنامج", "البرنامج", "اسم"),
        "code": ("code", "program code", "كود", "الكود", "رمز البرنامج"),
        "degree": ("degree", "الدرجة", "الدرجه", "نوع الدرجة"),
        "duration_years": ("duration_years", "duration", "years", "مدة الدراسة", "مده الدراسه", "سنوات", "المدة"),
        "total_credit_hours": ("total_credit_hours", "credit_hours", "credits", "الساعات المعتمدة", "ساعات معتمدة", "الساعات"),
        "study_mode": ("study_mode", "mode", "نظام الدراسة", "نمط الدراسة"),
    },
    "courses": {
        "code": ("code", "course code", "كود المقرر", "رمز المقرر"),
        "title": ("title", "name", "course", "course title", "اسم المقرر", "المقرر", "عنوان المقرر"),
        "credit_hours": ("credit_hours", "credits", "hours", "الساعات المعتمدة", "الساعات", "ساعات"),
        "category": ("category", "type", "النوع", "التصنيف", "فئة المقرر"),
        "year_level": ("year_level", "level", "year", "المستوى", "السنة"),
        "is_practical": ("is_practical", "practical", "عملي", "نظري", "هل عملي"),
    },
    "instructors": {
        "name": ("name", "instructor", "instructor name", "الاسم", "اسم عضو هيئة التدريس", "عضو هيئة التدريس"),
        "degree": ("degree", "qualification", "الدرجة العلمية", "المؤهل", "الدرجة"),
        "rank": ("rank", "الرتبة", "الدرجة الوظيفية", "المسمى"),
        "years_experience": ("years_experience", "experience", "الخبرة", "سنوات الخبرة"),
        "publications": ("publications", "papers", "الأبحاث", "الابحاث", "عدد الأبحاث"),
        "is_full_time": ("is_full_time", "full_time", "دوام كامل", "بدوام كامل", "نوع التوظيف"),
    },
    "students": {
        "academic_year": ("academic_year", "year", "العام الدراسي", "السنة الدراسية", "العام"),
        "enrolled": ("enrolled", "students", "عدد الطلاب", "المسجلين", "المسجلون"),
        "graduated": ("graduated", "graduates", "المتخرجين", "المتخرجون", "عدد المتخرجين"),
        "gpa_avg": ("gpa_avg", "gpa", "average gpa", "المعدل", "المعدل التراكمي", "متوسط المعدل"),
        "pass_rate": ("pass_rate", "pass", "نسبة النجاح", "معدل النجاح"),
        "attendance_rate": ("attendance_rate", "attendance", "نسبة الحضور", "الحضور"),
    },
}

REQUIRED_COLUMNS = {
    "program": ("name",),
    "courses": ("title",),
    "instructors": ("name",),
    "students": ("academic_year",),
}


@dataclass
class ImportReport:
    kind: str
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "created": self.created,
            "updated": self.updated,
            "skipped": self.skipped,
            "errors": self.errors,
        }


def import_file(
    db: Session,
    path: str | Path,
    kind: str,
    *,
    program_id: int | None = None,
    created_by: int | None = None,
) -> dict:
    kind = kind.lower().strip()
    if kind not in KIND_COLUMNS:
        raise ValueError(f"Unknown import kind: {kind}. Use one of {', '.join(KIND_COLUMNS)}")
    path = Path(path)
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError("Only .csv and .xlsx/.xlsm files are supported for structured import")

    headers, rows = read_table(path)
    mapped = _map_rows(headers, rows, kind)
    if not mapped:
        raise ValueError("No usable rows found (check the column headers and values)")

    if kind == "program":
        report = _import_program(db, mapped, program_id=program_id, created_by=created_by)
    else:
        if program_id is None:
            raise ValueError(f"program_id is required to import {kind}")
        if db.get(Program, program_id) is None:
            raise ValueError(f"Program {program_id} not found")
        if kind == "courses":
            report = _import_courses(db, mapped, program_id)
        elif kind == "instructors":
            report = _import_instructors(db, mapped, program_id)
        else:
            report = _import_students(db, mapped, program_id)
    db.commit()
    return report.as_dict()


def find_program(db: Session, path: str | Path) -> Program | None:
    """Locate the program described by a program CSV/XLSX after importing it."""
    path = Path(path)
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return None
    headers, rows = read_table(path)
    mapped = _map_rows(headers, rows, "program")
    if not mapped:
        return None
    code = _text(mapped[0].get("code"))
    name = _text(mapped[0].get("name"))
    if code:
        program = db.scalar(select(Program).where(Program.code == code))
        if program is not None:
            return program
    if name:
        return db.scalar(select(Program).where(Program.name == name))
    return None


def read_table(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
            reader = csv.DictReader(fh, delimiter=delimiter)
            headers = [h for h in (reader.fieldnames or []) if h is not None]
            return headers, [dict(row) for row in reader]

    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - dependency is in requirements
        raise RuntimeError("openpyxl is not installed; cannot read Excel files") from exc

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        raw_headers = next(rows_iter)
    except StopIteration as exc:
        raise ValueError("Excel file is empty") from exc
    headers = [str(h).strip() if h is not None else "" for h in raw_headers]
    rows: list[dict[str, str]] = []
    for values in rows_iter:
        if values is None or all(v is None or str(v).strip() == "" for v in values):
            continue
        row = {}
        for header, value in zip(headers, values):
            if header:
                row[header] = "" if value is None else str(value).strip()
        rows.append(row)
    wb.close()
    return headers, rows


def _map_rows(headers: list[str], rows: list[dict[str, str]], kind: str) -> list[dict[str, object]]:
    aliases = KIND_COLUMNS[kind]
    resolved: dict[str, str] = {}
    normalized_headers = {_norm(h): h for h in headers if h}
    for target, options in aliases.items():
        for option in options:
            match = normalized_headers.get(_norm(option))
            if match is not None:
                resolved[target] = match
                break

    missing = [c for c in REQUIRED_COLUMNS[kind] if c not in resolved]
    if missing:
        raise ValueError(f"Missing required column(s) for {kind}: {', '.join(missing)}. Headers found: {', '.join(headers)}")

    mapped: list[dict[str, object]] = []
    for raw in rows:
        row = {target: _text(raw.get(source)) for target, source in resolved.items()}
        if all(v in ("", None) for v in row.values()):
            continue
        mapped.append(row)
    return mapped


def _import_program(db: Session, rows: list[dict[str, object]], *, program_id: int | None, created_by: int | None) -> ImportReport:
    report = ImportReport("program")
    for row in rows:
        name = _text(row.get("name"))
        if not name:
            report.skipped += 1
            continue
        code = _text(row.get("code")) or None
        program = db.get(Program, program_id) if program_id else None
        if program is None and code:
            program = db.scalar(select(Program).where(Program.code == code))
        if program is None:
            program = Program(name=name, code=code, created_by=created_by)
            db.add(program)
            db.flush()
            report.created += 1
        else:
            program.name = name
            if code:
                program.code = code
            report.updated += 1
        program.degree = _text(row.get("degree")) or program.degree
        program.study_mode = _text(row.get("study_mode")) or program.study_mode
        program.duration_years = _float(row.get("duration_years"), program.duration_years or 0.0) or 0.0
        program.total_credit_hours = _float(row.get("total_credit_hours"), program.total_credit_hours or 0.0) or 0.0
    return report


def _import_courses(db: Session, rows: list[dict[str, object]], program_id: int) -> ImportReport:
    report = ImportReport("courses")
    for row in rows:
        title = _text(row.get("title"))
        if not title:
            report.skipped += 1
            continue
        code = _text(row.get("code")) or None
        existing = None
        if code:
            existing = db.scalar(select(ProgramCourse).where(ProgramCourse.program_id == program_id, ProgramCourse.code == code))
        if existing is None:
            existing = db.scalar(select(ProgramCourse).where(ProgramCourse.program_id == program_id, ProgramCourse.title == title))
        if existing is None:
            existing = ProgramCourse(program_id=program_id, title=title, code=code)
            db.add(existing)
            report.created += 1
        else:
            report.updated += 1
        existing.title = title
        existing.code = code or existing.code
        existing.credit_hours = _float(row.get("credit_hours"), 0.0) or 0.0
        existing.category = _text(row.get("category")) or existing.category
        existing.year_level = _int(row.get("year_level"))
        existing.is_practical = _bool(row.get("is_practical"))
    return report


def _import_instructors(db: Session, rows: list[dict[str, object]], program_id: int) -> ImportReport:
    report = ImportReport("instructors")
    for row in rows:
        name = _text(row.get("name"))
        if not name:
            report.skipped += 1
            continue
        existing = db.scalar(select(Instructor).where(Instructor.program_id == program_id, Instructor.name == name))
        if existing is None:
            existing = Instructor(program_id=program_id, name=name)
            db.add(existing)
            report.created += 1
        else:
            report.updated += 1
        existing.degree = _degree(row.get("degree"))
        existing.rank = _text(row.get("rank")) or existing.rank
        existing.years_experience = _float(row.get("years_experience"), 0.0) or 0.0
        existing.publications = _int(row.get("publications")) or 0
        existing.is_full_time = _bool(row.get("is_full_time"), default=True)
    return report


def _import_students(db: Session, rows: list[dict[str, object]], program_id: int) -> ImportReport:
    report = ImportReport("students")
    for row in rows:
        year = _text(row.get("academic_year"))
        if not year:
            report.skipped += 1
            continue
        existing = db.scalar(
            select(StudentCohort).where(StudentCohort.program_id == program_id, StudentCohort.academic_year == year)
        )
        if existing is None:
            existing = StudentCohort(program_id=program_id, academic_year=year)
            db.add(existing)
            report.created += 1
        else:
            report.updated += 1
        existing.enrolled = _int(row.get("enrolled")) or 0
        existing.graduated = _int(row.get("graduated")) or 0
        existing.gpa_avg = _float(row.get("gpa_avg"))
        existing.pass_rate = _float(row.get("pass_rate"))
        existing.attendance_rate = _float(row.get("attendance_rate"))
    return report


def _norm(value: str) -> str:
    return (
        (value or "")
        .strip()
        .casefold()
        .replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("_", " ")
        .replace("-", " ")
        .replace("  ", " ")
    )


def _text(value) -> str:
    return str(value).strip() if value is not None else ""


def _float(value, default: float | None = None) -> float | None:
    text = _text(value)
    if not text:
        return default
    text = _translate_digits(text).replace(",", ".")
    text = text.replace("%", "").strip()
    try:
        return float(text)
    except ValueError:
        return default


def _int(value) -> int | None:
    number = _float(value)
    return int(round(number)) if number is not None else None


def _bool(value, default: bool = False) -> bool:
    text = _norm(_text(value))
    if not text:
        return default
    if text in ("1", "true", "yes", "y", "عملي", "نعم", "full time", "full-time", "دوام كامل", "بدوام كامل"):
        return True
    if text in ("0", "false", "no", "n", "نظري", "لا", "part time", "part-time", "دوام جزئي"):
        return False
    return default


def _degree(value) -> DegreeLevel:
    text = _norm(_text(value))
    if any(k in text for k in ("phd", "doctor", "دكتور")):
        return DegreeLevel.PHD
    if any(k in text for k in ("master", "ماجستير")):
        return DegreeLevel.MASTERS
    if any(k in text for k in ("bachelor", "بكالوريوس", "ليسانس")):
        return DegreeLevel.BACHELOR
    return DegreeLevel.OTHER


def _translate_digits(text: str) -> str:
    out = []
    for ch in text:
        if "\u0660" <= ch <= "\u0669":
            out.append(str(ord(ch) - ord("\u0660")))
        elif "\u06F0" <= ch <= "\u06F9":
            out.append(str(ord(ch) - ord("\u06F0")))
        else:
            out.append(ch)
    return "".join(out)
