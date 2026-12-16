"""Schemas for structured program data and compliance."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from backend.database.models import ComplianceStatus, DegreeLevel


class ProgramCreate(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    code: str | None = None
    degree: str | None = None
    duration_years: float = Field(default=0, ge=0, le=20)
    total_credit_hours: float = Field(default=0, ge=0, le=1000)
    study_mode: str | None = None
    university_id: int | None = None
    faculty_id: int | None = None
    department_id: int | None = None
    source_document_id: int | None = None


class ProgramUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    degree: str | None = None
    duration_years: float | None = Field(default=None, ge=0, le=20)
    total_credit_hours: float | None = Field(default=None, ge=0, le=1000)
    study_mode: str | None = None
    university_id: int | None = None
    faculty_id: int | None = None
    department_id: int | None = None
    source_document_id: int | None = None


class ProgramOut(BaseModel):
    id: int
    code: str | None
    name: str
    degree: str | None
    duration_years: float
    total_credit_hours: float
    study_mode: str | None
    university_id: int | None
    faculty_id: int | None
    department_id: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


class CourseIn(BaseModel):
    title: str = Field(min_length=1, max_length=512)
    code: str | None = None
    credit_hours: float = Field(default=0, ge=0, le=60)
    category: str | None = None
    year_level: int | None = Field(default=None, ge=1, le=12)
    is_practical: bool = False
    source_document_id: int | None = None


class CourseOut(CourseIn):
    id: int
    program_id: int

    model_config = {"from_attributes": True}


class InstructorIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    degree: DegreeLevel = DegreeLevel.OTHER
    rank: str | None = None
    years_experience: float = Field(default=0, ge=0, le=80)
    publications: int = Field(default=0, ge=0)
    is_full_time: bool = True
    source_document_id: int | None = None


class InstructorOut(InstructorIn):
    id: int
    program_id: int

    model_config = {"from_attributes": True}


class CohortIn(BaseModel):
    academic_year: str = Field(min_length=1, max_length=32)
    enrolled: int = Field(default=0, ge=0)
    graduated: int = Field(default=0, ge=0)
    gpa_avg: float | None = Field(default=None, ge=0, le=100)
    pass_rate: float | None = Field(default=None, ge=0, le=100)
    attendance_rate: float | None = Field(default=None, ge=0, le=100)
    source_document_id: int | None = None


class CohortOut(CohortIn):
    id: int
    program_id: int

    model_config = {"from_attributes": True}


class RequirementIn(BaseModel):
    title: str = Field(min_length=1, max_length=512)
    metric: str = Field(min_length=1, max_length=64)
    operator: str = Field(default=">=", pattern=r"^(>=|<=|>|<|==|between)$")
    threshold: float = 0
    threshold_max: float | None = None
    code: str | None = None
    unit: str | None = None
    description: str | None = None
    category: str | None = None
    source_document_id: int | None = None
    page_number: int | None = Field(default=None, ge=1)
    is_active: bool = True


class RequirementUpdate(BaseModel):
    title: str | None = None
    metric: str | None = None
    operator: str | None = Field(default=None, pattern=r"^(>=|<=|>|<|==|between)$")
    threshold: float | None = None
    threshold_max: float | None = None
    code: str | None = None
    unit: str | None = None
    description: str | None = None
    category: str | None = None
    source_document_id: int | None = None
    page_number: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class RequirementOut(RequirementIn):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class ComplianceAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    program_id: int | None = None
    language: str | None = Field(default=None, pattern=r"^(ar|en)$")


class ComplianceAskResponse(BaseModel):
    answer: str
    program: dict
    overall_status: ComplianceStatus
    score: float
    model_probability: float | None
    metric: str | None
    requirements: list[dict]


class ImportResponse(BaseModel):
    kind: str
    created: int
    updated: int
    skipped: int
    errors: list[str]
