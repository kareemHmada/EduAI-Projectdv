"""Default ministry rules.

These are a *starter template*, not an official ministry document. They are
stored in the database and can be edited through ``PATCH /compliance/requirements/{id}``
or the CLI so the university can match the exact official thresholds.

A requirement with no data yields ``insufficient_data`` (never a false "met").
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database.models import MinistryRequirement

DEFAULT_REQUIREMENTS: list[dict] = [
    {
        "code": "MIN-DURATION",
        "title": "مدة الدراسة لا تقل عن 4 سنوات",
        "metric": "duration_years",
        "operator": ">=",
        "threshold": 4,
        "unit": "years",
        "category": "program",
        "description": "Default template: minimum study duration. Edit to match the official rule.",
    },
    {
        "code": "MIN-CREDITS",
        "title": "الساعات المعتمدة لا تقل عن 120",
        "metric": "total_credit_hours",
        "operator": ">=",
        "threshold": 120,
        "unit": "hours",
        "category": "curriculum",
        "description": "Default template: minimum total credit hours for a bachelor program.",
    },
    {
        "code": "MIN-PHD",
        "title": "نسبة أعضاء هيئة التدريس من حملة الدكتوراه لا تقل عن 50%",
        "metric": "phd_ratio",
        "operator": ">=",
        "threshold": 50,
        "unit": "%",
        "category": "faculty",
        "description": "Default template: share of PhD holders among teaching staff.",
    },
    {
        "code": "MAX-STUDENT-FACULTY",
        "title": "نسبة الطلاب لكل عضو هيئة تدريس لا تزيد عن 30",
        "metric": "student_faculty_ratio",
        "operator": "<=",
        "threshold": 30,
        "unit": "students/instructor",
        "category": "faculty",
        "description": "Default template: maximum students per instructor.",
    },
    {
        "code": "MIN-PASS",
        "title": "نسبة النجاح لا تقل عن 75%",
        "metric": "pass_rate",
        "operator": ">=",
        "threshold": 75,
        "unit": "%",
        "category": "students",
        "description": "Default template: minimum student pass rate.",
    },
    {
        "code": "MIN-ATTENDANCE",
        "title": "نسبة الحضور لا تقل عن 75%",
        "metric": "attendance_rate",
        "operator": ">=",
        "threshold": 75,
        "unit": "%",
        "category": "students",
        "description": "Default template: minimum attendance rate.",
    },
    {
        "code": "MIN-GRADUATION",
        "title": "نسبة التخرج لا تقل عن 70%",
        "metric": "graduation_rate",
        "operator": ">=",
        "threshold": 70,
        "unit": "%",
        "category": "students",
        "description": "Default template: graduated / enrolled for the latest cohort.",
    },
    {
        "code": "MIN-FULL-TIME",
        "title": "نسبة أعضاء هيئة التدريس بدوام كامل لا تقل عن 60%",
        "metric": "full_time_ratio",
        "operator": ">=",
        "threshold": 60,
        "unit": "%",
        "category": "faculty",
        "description": "Default template: share of full-time teaching staff.",
    },
]


def ensure_default_requirements(db: Session) -> int:
    """Insert the starter rules only when no requirement exists. Returns rows added."""
    existing = db.scalar(select(func.count()).select_from(MinistryRequirement))
    if existing:
        return 0
    for row in DEFAULT_REQUIREMENTS:
        db.add(MinistryRequirement(**row))
    db.commit()
    return len(DEFAULT_REQUIREMENTS)
