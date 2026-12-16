"""Detect natural-language compliance questions and their target metric.

The user asks free-form questions such as:

    هل مدة الدراسة مستوفية لمتطلبات الوزارة؟
    Is the PhD ratio acceptable?
    ما وضع مستوى الطلاب؟

Keyword matching is deliberately conservative: only questions that clearly
mention compliance/ministry wording are routed to the structured engine.
Everything else stays on the normal RAG path.
"""
from __future__ import annotations

import re

from backend.compliance.metrics import FEATURE_KEYS

GENERAL_KEYWORDS = (
    "متطلب الوزار",
    "متطلبات الوزار",
    "الوزار",
    "وزاري",
    "مستوف",
    "امتثال",
    "التزام",
    "اعتماد",
    "ministry",
    "complian",
    "accredit",
    "requirements met",
    "requirement met",
    "meets the requirement",
)

METRIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "duration_years": (
        "مدة الدراسة",
        "مده الدراسه",
        "سنوات الدراسة",
        "سنوات الدراسه",
        "مدة البرنامج",
        "duration",
        "study duration",
        "program length",
    ),
    "total_credit_hours": (
        "ساعة معتمدة",
        "ساعات معتمدة",
        "الساعات المعتمدة",
        "ساعات معتمده",
        "credit hour",
        "credit hours",
        "credits",
    ),
    "phd_ratio": (
        "دكتوراه",
        "كفاءة الدكتور",
        "كفاءه الدكتور",
        "كفاءة أعضاء هيئة التدريس",
        "كفاءه اعضاء هيئه التدريس",
        "نسبة الدكتوراه",
        "phd",
        "doctorate",
        "faculty quality",
    ),
    "student_faculty_ratio": (
        "نسبة الطلاب لكل",
        "طلاب لكل عضو",
        "عدد الطلاب لكل",
        "student faculty",
        "student-to-faculty",
        "student instructor ratio",
    ),
    "pass_rate": (
        "نسبة النجاح",
        "نسبه النجاح",
        "معدل النجاح",
        "pass rate",
        "success rate",
    ),
    "avg_gpa": (
        "المعدل التراكمي",
        "المعدل",
        "مستوى الطلاب",
        "مستوي الطلاب",
        "gpa",
        "student level",
        "student performance",
    ),
    "attendance_rate": (
        "الحضور",
        "الغياب",
        "attendance",
        "absenteeism",
    ),
    "graduation_rate": (
        "نسبة التخرج",
        "نسبه التخرج",
        "التخرج",
        "graduation rate",
        "graduate rate",
    ),
    "practical_ratio": (
        "الساعات العملية",
        "نسبة العملي",
        "الجانب العملي",
        "practical",
        "hands-on",
    ),
    "full_time_ratio": (
        "دوام كامل",
        "بدوام كامل",
        "full time",
        "full-time",
    ),
    "avg_experience_years": (
        "سنوات الخبرة",
        "الخبرة",
        "experience",
    ),
    "publications_per_instructor": (
        "الأبحاث",
        "الابحاث",
        "النشر",
        "publications",
        "research output",
    ),
    "courses_count": (
        "عدد المقررات",
        "عدد المقررات الدراسية",
        "المقررات",
        "المقررات الدراسية",
        "courses",
        "course count",
    ),
}


def normalize(text: str) -> str:
    text = (text or "").casefold()
    text = re.sub(r"[\u064B-\u0652]", "", text)  # Arabic diacritics
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه")
    return re.sub(r"\s+", " ", text).strip()


def is_compliance_question(question: str) -> bool:
    """Only route to the structured engine when compliance intent is explicit.

    A metric keyword alone ("graduation", "credit hours") must NOT hijack a
    normal document question. The user has to mention ministry/compliance
    wording, e.g. "متطلبات الوزارة" or "هل البرنامج مستوفي".
    """
    q = normalize(question)
    return any(normalize(k) in q for k in GENERAL_KEYWORDS)


def detect_metric(question: str) -> str | None:
    q = normalize(question)
    best: tuple[int, str] | None = None
    for metric, keywords in METRIC_KEYWORDS.items():
        for keyword in keywords:
            k = normalize(keyword)
            if k and k in q:
                score = len(k)
                if best is None or score > best[0]:
                    best = (score, metric)
    return best[1] if best else None


def wants_overall(question: str) -> bool:
    q = normalize(question)
    phrases = (
        "كل المتطلبات",
        "جميع المتطلبات",
        "بشكل عام",
        "الوضع العام",
        "هل البرنامج مستوفي",
        "هل البرنامج مستوف",
        "overall",
        "all requirements",
        "fully compliant",
    )
    return any(normalize(p) in q for p in phrases)


def metric_is_supported(metric: str) -> bool:
    return metric in FEATURE_KEYS
