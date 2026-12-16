"""Structured program data + ministry compliance routes.

Quality/admin only: these tables contain faculty and student-level data.
prefix /compliance for rules/evaluation, /programs for the data itself.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import require_quality
from backend.compliance import questions, service
from backend.compliance.importers import import_file
from backend.compliance.requirements import ensure_default_requirements
from backend.database.models import (
    ComplianceRun,
    Instructor,
    MinistryRequirement,
    Program,
    ProgramCourse,
    StudentCohort,
    User,
)
from backend.database.session import get_db
from backend.ml import compliance_model
from backend.schemas.compliance import (
    CohortIn,
    CohortOut,
    ComplianceAskRequest,
    ComplianceAskResponse,
    CourseIn,
    CourseOut,
    ImportResponse,
    InstructorIn,
    InstructorOut,
    ProgramCreate,
    ProgramOut,
    ProgramUpdate,
    RequirementIn,
    RequirementOut,
    RequirementUpdate,
)

router = APIRouter(tags=["compliance"])


# ------------------------------- programs ----------------------------------
@router.post("/programs", response_model=ProgramOut, status_code=status.HTTP_201_CREATED)
def create_program(
    payload: ProgramCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    data = payload.model_dump()
    data["university_id"] = data.get("university_id") or user.university_id
    data["faculty_id"] = data.get("faculty_id") or user.faculty_id
    data["department_id"] = data.get("department_id") or user.department_id
    program = Program(**data, created_by=user.id)
    db.add(program)
    db.commit()
    db.refresh(program)
    return ProgramOut.model_validate(program)


@router.get("/programs", response_model=list[ProgramOut])
def list_programs(db: Session = Depends(get_db), user: User = Depends(require_quality)):
    rows = db.scalars(select(Program).order_by(Program.id.desc()))
    return [ProgramOut.model_validate(p) for p in rows]


@router.post("/programs/import", response_model=ImportResponse)
async def import_program_data(
    file: UploadFile = File(...),
    kind: str = Form(...),
    program_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    """Import CSV/XLSX: kind = program | courses | instructors | students."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".csv", ".xlsx", ".xlsm"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Use .csv or .xlsx/.xlsm")
    data = await file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Import file exceeds 20 MB")

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as fh:
            fh.write(data)
            tmp_path = Path(fh.name)
        report = import_file(db, tmp_path, kind, program_id=program_id, created_by=user.id)
        return ImportResponse(**report)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    finally:
        db.rollback()
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


@router.get("/programs/{program_id}", response_model=ProgramOut)
def get_program(program_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    return ProgramOut.model_validate(_program_or_404(db, program_id))


@router.patch("/programs/{program_id}", response_model=ProgramOut)
def update_program(
    program_id: int,
    payload: ProgramUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    program = _program_or_404(db, program_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(program, key, value)
    db.commit()
    db.refresh(program)
    return ProgramOut.model_validate(program)


@router.delete("/programs/{program_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_program(program_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    db.delete(_program_or_404(db, program_id))
    db.commit()
    return None


# -------------------------- program children -------------------------------
@router.post("/programs/{program_id}/courses", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def add_course(program_id: int, payload: CourseIn, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _program_or_404(db, program_id)
    row = ProgramCourse(program_id=program_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return CourseOut.model_validate(row)


@router.get("/programs/{program_id}/courses", response_model=list[CourseOut])
def list_courses(program_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _program_or_404(db, program_id)
    rows = db.scalars(select(ProgramCourse).where(ProgramCourse.program_id == program_id).order_by(ProgramCourse.id))
    return [CourseOut.model_validate(r) for r in rows]


@router.delete("/programs/{program_id}/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(program_id: int, course_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    row = db.get(ProgramCourse, course_id)
    if row is None or row.program_id != program_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found")
    db.delete(row)
    db.commit()
    return None


@router.post("/programs/{program_id}/instructors", response_model=InstructorOut, status_code=status.HTTP_201_CREATED)
def add_instructor(program_id: int, payload: InstructorIn, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _program_or_404(db, program_id)
    row = Instructor(program_id=program_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return InstructorOut.model_validate(row)


@router.get("/programs/{program_id}/instructors", response_model=list[InstructorOut])
def list_instructors(program_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _program_or_404(db, program_id)
    rows = db.scalars(select(Instructor).where(Instructor.program_id == program_id).order_by(Instructor.id))
    return [InstructorOut.model_validate(r) for r in rows]


@router.delete("/programs/{program_id}/instructors/{instructor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_instructor(program_id: int, instructor_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    row = db.get(Instructor, instructor_id)
    if row is None or row.program_id != program_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Instructor not found")
    db.delete(row)
    db.commit()
    return None


@router.post("/programs/{program_id}/cohorts", response_model=CohortOut, status_code=status.HTTP_201_CREATED)
def add_cohort(program_id: int, payload: CohortIn, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _program_or_404(db, program_id)
    row = StudentCohort(program_id=program_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return CohortOut.model_validate(row)


@router.get("/programs/{program_id}/cohorts", response_model=list[CohortOut])
def list_cohorts(program_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _program_or_404(db, program_id)
    rows = db.scalars(select(StudentCohort).where(StudentCohort.program_id == program_id).order_by(StudentCohort.academic_year))
    return [CohortOut.model_validate(r) for r in rows]


@router.delete("/programs/{program_id}/cohorts/{cohort_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_cohort(program_id: int, cohort_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    row = db.get(StudentCohort, cohort_id)
    if row is None or row.program_id != program_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cohort not found")
    db.delete(row)
    db.commit()
    return None


# ------------------------------ requirements -------------------------------
@router.get("/compliance/requirements", response_model=list[RequirementOut])
def list_requirements(db: Session = Depends(get_db), user: User = Depends(require_quality)):
    ensure_default_requirements(db)
    rows = db.scalars(select(MinistryRequirement).order_by(MinistryRequirement.id))
    return [RequirementOut.model_validate(r) for r in rows]


@router.post("/compliance/requirements", response_model=RequirementOut, status_code=status.HTTP_201_CREATED)
def create_requirement(payload: RequirementIn, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    row = MinistryRequirement(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return RequirementOut.model_validate(row)


@router.patch("/compliance/requirements/{requirement_id}", response_model=RequirementOut)
def update_requirement(
    requirement_id: int,
    payload: RequirementUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    row = db.get(MinistryRequirement, requirement_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return RequirementOut.model_validate(row)


@router.delete("/compliance/requirements/{requirement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement(requirement_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    row = db.get(MinistryRequirement, requirement_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found")
    db.delete(row)
    db.commit()
    return None


# ------------------------------- evaluate ----------------------------------
@router.post("/programs/{program_id}/compliance")
def evaluate_program(
    program_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    try:
        return service.evaluate_program(
            db,
            program_id,
            user_id=user.id,
            settings=request.app.state.settings,
            persist=True,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get("/programs/{program_id}/compliance")
def preview_program_compliance(
    program_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    try:
        return service.evaluate_program(
            db,
            program_id,
            user_id=user.id,
            settings=request.app.state.settings,
            persist=False,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get("/programs/{program_id}/compliance/history")
def compliance_history(program_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _program_or_404(db, program_id)
    rows = db.scalars(
        select(ComplianceRun).where(ComplianceRun.program_id == program_id).order_by(ComplianceRun.id.desc()).limit(50)
    )
    return [
        {
            "id": r.id,
            "overall_status": r.overall_status.value,
            "score": r.score,
            "model_probability": r.model_probability,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/compliance/ask", response_model=ComplianceAskResponse)
def compliance_ask(
    payload: ComplianceAskRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    """Ask a natural-language compliance question (structured answer, not RAG)."""
    metric = None if questions.wants_overall(payload.question) else questions.detect_metric(payload.question)
    try:
        program = service.resolve_program(db, payload.question, payload.program_id)
        evaluation = service.evaluate_program(
            db,
            program.id,
            user_id=user.id,
            settings=request.app.state.settings,
            persist=True,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))

    language = payload.language or ("ar" if questions.normalize(payload.question) and _is_arabic(payload.question) else "en")
    answer = service.format_answer(evaluation, metric=metric, language=language)
    selected = evaluation["requirements"]
    if metric:
        selected = [r for r in selected if r["metric"] == metric]
    return ComplianceAskResponse(
        answer=answer,
        program=evaluation["program"],
        overall_status=evaluation["overall_status"],
        score=evaluation["score"],
        model_probability=evaluation["model_probability"],
        metric=metric,
        requirements=selected,
    )


# -------------------------------- model ------------------------------------
@router.get("/compliance/model")
def get_model_info(request: Request, user: User = Depends(require_quality)):
    info = compliance_model.model_info(request.app.state.settings)
    return info.__dict__


@router.post("/compliance/model/train")
async def train_model_endpoint(
    request: Request,
    file: UploadFile | None = File(default=None),
    samples: int = Form(default=4000),
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    """Train on an uploaded labelled CSV, or regenerate the synthetic model."""
    settings = request.app.state.settings
    if file is None:
        requirements = service.active_requirements(db)
        payload = compliance_model.ensure_model(
            [{"metric": r.metric, "operator": r.operator, "threshold": r.threshold, "threshold_max": r.threshold_max} for r in requirements],
            settings=settings,
            samples=max(200, min(samples, 20000)),
            force=True,
        )
        return {"trained": True, "metadata": payload["metadata"]}

    suffix = Path(file.filename or "").suffix.lower()
    if suffix != ".csv":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Training file must be .csv")
    data = await file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as fh:
            fh.write(data)
            tmp_path = Path(fh.name)
        payload = compliance_model.train_from_csv(
            tmp_path, source=f"csv:{Path(file.filename or 'training.csv').name}", settings=settings
        )
        return {"trained": True, "metadata": payload["metadata"]}
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


# -------------------------------- helpers ----------------------------------
def _program_or_404(db: Session, program_id: int) -> Program:
    program = db.get(Program, program_id)
    if program is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Program not found")
    return program


def _is_arabic(text: str) -> bool:
    arabic = sum(1 for ch in text if "\u0600" <= ch <= "\u06FF")
    letters = sum(1 for ch in text if ch.isalpha())
    return bool(letters) and arabic / letters >= 0.4
