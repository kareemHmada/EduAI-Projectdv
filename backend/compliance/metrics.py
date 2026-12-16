"""Turn a Program profile into comparable metrics for compliance rules.

The metrics are computed from the structured tables only (`Program`,
`ProgramCourse`, `Instructor`, `StudentCohort`). A metric that cannot be
computed is returned as ``None`` so the rule engine reports ``insufficient_data``
instead of silently treating it as zero.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend.database.models import DegreeLevel, Program

# Stable feature order shared by the rule engine, the API and the ML model.
FEATURE_KEYS: tuple[str, ...] = (
    "duration_years",
    "total_credit_hours",
    "phd_ratio",
    "student_faculty_ratio",
    "pass_rate",
    "avg_gpa",
    "attendance_rate",
    "practical_ratio",
    "graduation_rate",
    "courses_count",
    "full_time_ratio",
    "avg_experience_years",
    "publications_per_instructor",
)

METRIC_INFO: dict[str, dict[str, str]] = {
    "duration_years": {"ar": "مدة الدراسة (سنوات)", "en": "Program duration (years)", "unit": "years"},
    "total_credit_hours": {"ar": "الساعات المعتمدة", "en": "Total credit hours", "unit": "hours"},
    "phd_ratio": {"ar": "نسبة حملة الدكتوراه", "en": "PhD-holder ratio", "unit": "%"},
    "student_faculty_ratio": {"ar": "نسبة الطلاب لكل عضو هيئة تدريس", "en": "Students per instructor", "unit": "students/instructor"},
    "pass_rate": {"ar": "نسبة النجاح", "en": "Pass rate", "unit": "%"},
    "avg_gpa": {"ar": "متوسط المعدل التراكمي", "en": "Average GPA", "unit": "GPA"},
    "attendance_rate": {"ar": "نسبة الحضور", "en": "Attendance rate", "unit": "%"},
    "practical_ratio": {"ar": "نسبة الساعات العملية", "en": "Practical credit ratio", "unit": "%"},
    "graduation_rate": {"ar": "نسبة التخرج", "en": "Graduation rate", "unit": "%"},
    "courses_count": {"ar": "عدد المقررات", "en": "Number of courses", "unit": "courses"},
    "full_time_ratio": {"ar": "نسبة أعضاء هيئة التدريس بدوام كامل", "en": "Full-time instructor ratio", "unit": "%"},
    "avg_experience_years": {"ar": "متوسط سنوات الخبرة", "en": "Average experience", "unit": "years"},
    "publications_per_instructor": {"ar": "متوسط الأبحاث لكل عضو", "en": "Publications per instructor", "unit": "papers"},
}


@dataclass
class ProgramMetrics:
    values: dict[str, float | None]
    latest_cohort_year: str | None
    course_count: int
    instructor_count: int
    cohort_count: int

    def as_features(self) -> dict[str, float | None]:
        return dict(self.values)


def compute_metrics(program: Program) -> ProgramMetrics:
    """Compute every supported metric from the program's structured rows."""
    courses = list(program.courses)
    instructors = list(program.instructors)
    cohorts = sorted(program.cohorts, key=lambda c: (c.academic_year, c.id))
    latest = cohorts[-1] if cohorts else None

    course_credits = _sum(c.credit_hours for c in courses)
    total_credits = program.total_credit_hours if program.total_credit_hours else course_credits
    if not total_credits:
        total_credits = course_credits

    practical_credits = _sum(c.credit_hours for c in courses if c.is_practical)

    instructor_count = len(instructors)
    phd_count = sum(1 for i in instructors if i.degree == DegreeLevel.PHD)
    full_time_count = sum(1 for i in instructors if i.is_full_time)

    enrolled = latest.enrolled if latest else 0
    graduated = latest.graduated if latest else 0

    values: dict[str, float | None] = {
        "duration_years": _num(program.duration_years),
        "total_credit_hours": _num(total_credits),
        "phd_ratio": _pct(phd_count, instructor_count),
        "student_faculty_ratio": _ratio(enrolled, instructor_count),
        "pass_rate": _num(latest.pass_rate) if latest else None,
        "avg_gpa": _num(latest.gpa_avg) if latest else None,
        "attendance_rate": _num(latest.attendance_rate) if latest else None,
        "practical_ratio": _pct(practical_credits, total_credits),
        "graduation_rate": _pct(graduated, enrolled),
        "courses_count": float(len(courses)),
        "full_time_ratio": _pct(full_time_count, instructor_count),
        "avg_experience_years": _mean(i.years_experience for i in instructors),
        "publications_per_instructor": _mean(i.publications for i in instructors),
    }
    return ProgramMetrics(
        values={k: values.get(k) for k in FEATURE_KEYS},
        latest_cohort_year=latest.academic_year if latest else None,
        course_count=len(courses),
        instructor_count=instructor_count,
        cohort_count=len(cohorts),
    )


def get_program_metrics(db: Session, program_id: int) -> ProgramMetrics:
    program = db.get(Program, program_id)
    if program is None:
        raise ValueError(f"Program {program_id} not found")
    return compute_metrics(program)


def _num(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _sum(values) -> float:
    return float(sum(float(v or 0) for v in values))


def _mean(values) -> float | None:
    items = [float(v) for v in values if v is not None]
    return round(sum(items) / len(items), 4) if items else None


def _ratio(numerator: float, denominator: float) -> float | None:
    return round(float(numerator) / float(denominator), 4) if denominator else None


def _pct(numerator: float, denominator: float) -> float | None:
    if not denominator:
        return None
    return round(100.0 * float(numerator) / float(denominator), 4)
