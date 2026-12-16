"""Compliance engine: evaluate a program against ministry rules.

The rule result is authoritative. The ML probability is advisory and is stored
alongside the rule result for audit/history.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.compliance.metrics import METRIC_INFO, compute_metrics
from backend.compliance.requirements import ensure_default_requirements
from backend.config import Settings, get_settings
from backend.database.models import (
    ComplianceRun,
    ComplianceStatus,
    Document,
    MinistryRequirement,
    Program,
    User,
)
from backend.ml import compliance_model

DEGREE_STATUS_AR = {
    ComplianceStatus.MET: "مستوفٍ",
    ComplianceStatus.NOT_MET: "غير مستوفٍ",
    ComplianceStatus.INSUFFICIENT_DATA: "بيانات غير كافية",
}
DEGREE_STATUS_EN = {
    ComplianceStatus.MET: "met",
    ComplianceStatus.NOT_MET: "not met",
    ComplianceStatus.INSUFFICIENT_DATA: "insufficient data",
}


@dataclass
class RequirementResult:
    requirement: MinistryRequirement
    metric: str
    label_ar: str
    label_en: str
    unit: str
    value: float | None
    operator: str
    threshold: float
    threshold_max: float | None
    status: ComplianceStatus
    source_title: str | None = None
    page_number: int | None = None


def active_requirements(db: Session) -> list[MinistryRequirement]:
    ensure_default_requirements(db)
    return list(
        db.scalars(
            select(MinistryRequirement)
            .where(MinistryRequirement.is_active.is_(True))
            .order_by(MinistryRequirement.id)
        )
    )


def evaluate_program(
    db: Session,
    program_id: int,
    *,
    user_id: int | None = None,
    settings: Settings | None = None,
    train_model_if_missing: bool = True,
    persist: bool = True,
) -> dict:
    settings = settings or get_settings()
    program = db.get(Program, program_id)
    if program is None:
        raise ValueError(f"Program {program_id} not found")

    metrics = compute_metrics(program)
    requirements = active_requirements(db)
    results: list[RequirementResult] = []
    doc_titles = _document_titles(db, requirements)

    for req in requirements:
        info = METRIC_INFO.get(req.metric, {"ar": req.metric, "en": req.metric, "unit": req.unit or ""})
        value = metrics.values.get(req.metric)
        status = _status(value, req.operator, req.threshold, req.threshold_max)
        results.append(
            RequirementResult(
                requirement=req,
                metric=req.metric,
                label_ar=info["ar"],
                label_en=info["en"],
                unit=req.unit or info.get("unit", ""),
                value=value,
                operator=req.operator,
                threshold=req.threshold,
                threshold_max=req.threshold_max,
                status=status,
                source_title=doc_titles.get(req.source_document_id),
                page_number=req.page_number,
            )
        )

    counts = {status: sum(1 for r in results if r.status == status) for status in ComplianceStatus}
    overall = _overall(counts, len(results))
    score = round(100.0 * counts[ComplianceStatus.MET] / len(results), 2) if results else 0.0

    probability = None
    model_meta = compliance_model.model_info(settings).__dict__
    try:
        if train_model_if_missing and compliance_model.load_model(settings) is None:
            compliance_model.ensure_model(_requirement_dicts(requirements), settings=settings)
        probability = compliance_model.predict_probability(metrics.values, settings=settings)
        model_meta = compliance_model.model_info(settings).__dict__
    except Exception:  # model is advisory; never break the rule result
        probability = None

    payload = {
        "program": _program_out(program),
        "metrics": metrics.values,
        "requirements": [_result_out(r) for r in results],
        "counts": {k.value: v for k, v in counts.items()},
        "overall_status": overall.value,
        "score": score,
        "model_probability": probability,
        "model": model_meta,
        "training_note": (
            "The rule result is authoritative. model_probability is advisory and may be trained on "
            "synthetic or user-provided data; check model.source."
        ),
    }

    if persist:
        run = ComplianceRun(
            program_id=program.id,
            overall_status=overall,
            score=score,
            model_probability=probability,
            details=payload,
            created_by=user_id,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        payload["run_id"] = run.id
        payload["created_at"] = run.created_at.isoformat()
    return payload


def requirement_status_for_question(
    db: Session,
    program_id: int,
    metric: str | None,
    *,
    settings: Settings | None = None,
) -> dict:
    evaluation = evaluate_program(db, program_id, settings=settings)
    if metric is None:
        return evaluation
    match = next((r for r in evaluation["requirements"] if r["metric"] == metric), None)
    if match is None:
        raise ValueError(f"No active requirement for metric {metric}")
    return {**evaluation, "selected_requirement": match}


def resolve_program(db: Session, question: str, program_id: int | None = None) -> Program:
    if program_id is not None:
        program = db.get(Program, program_id)
        if program is None:
            raise ValueError(f"Program {program_id} not found")
        return program

    programs = list(db.scalars(select(Program).order_by(Program.id.desc())))
    if not programs:
        raise ValueError("No program data has been added yet")

    q = question.casefold()
    for program in programs:
        if program.code and program.code.casefold() in q:
            return program
        if program.name and program.name.casefold() in q:
            return program
    return programs[0]  # newest program


def format_answer(evaluation: dict, *, metric: str | None, language: str = "ar") -> str:
    ar = language != "en"
    program = evaluation["program"]
    counts = evaluation["counts"]
    status_map = DEGREE_STATUS_AR if ar else DEGREE_STATUS_EN
    probability = evaluation.get("model_probability")

    if metric is not None:
        req = evaluation.get("selected_requirement") or next(
            (r for r in evaluation["requirements"] if r["metric"] == metric), None
        )
        if req is None:
            return _no_requirement(ar, metric)
        return _format_one(req, program, status_map, ar, probability)

    lines: list[str] = []
    total = len(evaluation["requirements"])
    if ar:
        lines.append(f"تقييم برنامج **{program['name']}** مقابل متطلبات الوزارة:")
        lines.append(
            f"- إجمالي المتطلبات: {total} | مستوفٍ: {counts['met']} | غير مستوفٍ: {counts['not_met']} | بيانات غير كافية: {counts['insufficient_data']}"
        )
        worse = [r for r in evaluation["requirements"] if r["status"] != "met"]
        if worse:
            lines.append("- المتطلبات التي تحتاج انتباهًا:")
            for r in worse:
                lines.append(f"  • {r['title']}: {status_map[ComplianceStatus(r['status'])]} (الحالي {_fmt_value(r['value'], r['unit'])}، المطلوب {_rule_text(r)})")
        else:
            lines.append("- كل المتطلبات النشطة مستوفاة حسب البيانات الحالية.")
        if probability is not None:
            lines.append(f"- احتمالية الالتزام الكامل حسب النموذج التنبؤي: **{probability * 100:.1f}%** (تقديري وليس حكمًا رسميًا).")
        source = _sources_text(evaluation["requirements"], ar)
        if source:
            lines.append(source)
    else:
        lines.append(f"Compliance assessment for **{program['name']}**:")
        lines.append(
            f"- Total: {total} | met: {counts['met']} | not met: {counts['not_met']} | insufficient data: {counts['insufficient_data']}"
        )
        worse = [r for r in evaluation["requirements"] if r["status"] != "met"]
        if worse:
            lines.append("- Needs attention:")
            for r in worse:
                lines.append(f"  • {r['title']}: {status_map[ComplianceStatus(r['status'])]} (current {_fmt_value(r['value'], r['unit'])}, required {_rule_text(r)})")
        else:
            lines.append("- All active requirements are met by the current data.")
        if probability is not None:
            lines.append(f"- Predictive model probability of full compliance: **{probability * 100:.1f}%** (advisory, not an official decision).")
        source = _sources_text(evaluation["requirements"], ar)
        if source:
            lines.append(source)
    return "\n".join(lines)


def _format_one(req: dict, program: dict, status_map: dict, ar: bool, probability: float | None) -> str:
    status = ComplianceStatus(req["status"])
    if ar:
        text = (
            f"**{req['title']}** — برنامج {program['name']}\n"
            f"- القيمة الحالية: {_fmt_value(req['value'], req['unit'])}\n"
            f"- الحد المطلوب: {_rule_text(req)}\n"
            f"- الحالة: **{status_map[status]}**"
        )
        if req.get("source_title"):
            text += f"\n- المصدر: {req['source_title']}" + (f" — صفحة {req['page_number']}" if req.get("page_number") else "")
        if probability is not None:
            text += f"\n- احتمالية الالتزام الكامل (النموذج): {probability * 100:.1f}%"
        return text
    text = (
        f"**{req['title']}** — program {program['name']}\n"
        f"- Current value: {_fmt_value(req['value'], req['unit'])}\n"
        f"- Required: {_rule_text(req)}\n"
        f"- Status: **{status_map[status]}**"
    )
    if req.get("source_title"):
        text += f"\n- Source: {req['source_title']}" + (f" — page {req['page_number']}" if req.get("page_number") else "")
    if probability is not None:
        text += f"\n- Predictive probability of full compliance: {probability * 100:.1f}%"
    return text


def _no_requirement(ar: bool, metric: str) -> str:
    return f"لا يوجد متطلب نشط للمؤشر «{metric}»." if ar else f"No active requirement for metric '{metric}'."


def _status(value, operator: str, threshold: float, threshold_max: float | None) -> ComplianceStatus:
    if value is None:
        return ComplianceStatus.INSUFFICIENT_DATA
    value = float(value)
    if operator == ">=":
        ok = value >= threshold
    elif operator == "<=":
        ok = value <= threshold
    elif operator == ">":
        ok = value > threshold
    elif operator == "<":
        ok = value < threshold
    elif operator == "==":
        ok = abs(value - threshold) < 1e-9
    elif operator == "between" and threshold_max is not None:
        ok = threshold <= value <= threshold_max
    else:
        return ComplianceStatus.INSUFFICIENT_DATA
    return ComplianceStatus.MET if ok else ComplianceStatus.NOT_MET


def _overall(counts: dict, total: int) -> ComplianceStatus:
    if total == 0:
        return ComplianceStatus.INSUFFICIENT_DATA
    if counts[ComplianceStatus.NOT_MET]:
        return ComplianceStatus.NOT_MET
    if counts[ComplianceStatus.INSUFFICIENT_DATA]:
        return ComplianceStatus.INSUFFICIENT_DATA
    return ComplianceStatus.MET


def _result_out(r: RequirementResult) -> dict:
    return {
        "requirement_id": r.requirement.id,
        "code": r.requirement.code,
        "title": r.requirement.title,
        "description": r.requirement.description,
        "category": r.requirement.category,
        "metric": r.metric,
        "label_ar": r.label_ar,
        "label_en": r.label_en,
        "value": r.value,
        "unit": r.unit,
        "operator": r.operator,
        "threshold": r.threshold,
        "threshold_max": r.threshold_max,
        "status": r.status.value,
        "source_document_id": r.requirement.source_document_id,
        "source_title": r.source_title,
        "page_number": r.page_number,
    }


def _program_out(program: Program) -> dict:
    return {
        "id": program.id,
        "code": program.code,
        "name": program.name,
        "degree": program.degree,
        "duration_years": program.duration_years,
        "total_credit_hours": program.total_credit_hours,
        "study_mode": program.study_mode,
        "faculty_id": program.faculty_id,
        "department_id": program.department_id,
    }


def _requirement_dicts(requirements: list[MinistryRequirement]) -> list[dict]:
    return [
        {
            "metric": r.metric,
            "operator": r.operator,
            "threshold": r.threshold,
            "threshold_max": r.threshold_max,
        }
        for r in requirements
    ]


def _document_titles(db: Session, requirements: list[MinistryRequirement]) -> dict[int, str]:
    ids = {r.source_document_id for r in requirements if r.source_document_id}
    if not ids:
        return {}
    rows = db.scalars(select(Document).where(Document.id.in_(ids)))
    return {d.id: d.title for d in rows}


def _fmt_value(value, unit: str) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        text = f"{value:.2f}".rstrip("0").rstrip(".")
    else:
        text = str(value)
    return f"{text} {unit}".strip()


def _rule_text(req: dict) -> str:
    op = {"<=": "≤", ">=": "≥", "==": "=", "<": "<", ">": ">"}.get(req["operator"], req["operator"])
    if req["operator"] == "between" and req.get("threshold_max") is not None:
        return f"{req['threshold']} – {req['threshold_max']} {req['unit']}".strip()
    return f"{op} {req['threshold']} {req['unit']}".strip()


def _sources_text(requirements: list[dict], ar: bool) -> str:
    sources = [(r["source_title"], r.get("page_number")) for r in requirements if r.get("source_title")]
    if not sources:
        return ""
    seen: list[str] = []
    for title, page in sources:
        text = title + (f" ص {page}" if page else "")
        if text not in seen:
            seen.append(text)
    label = "المصادر: " if ar else "Sources: "
    return label + "؛ ".join(seen)
