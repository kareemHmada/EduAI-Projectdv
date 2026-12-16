"""SQLAlchemy models — PostgreSQL-ready, SQLite-compatible.

PostgreSQL holds the structured data and is the source of truth.
ChromaDB stores only vectors + light metadata; every retrieval hit is
re-verified against these tables.
"""
from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enum_type(e: type[enum.Enum]) -> Enum:
    # Portable VARCHAR + CHECK instead of native PG enum types; store the VALUES.
    return Enum(e, native_enum=False, length=32, validate_strings=True, values_callable=lambda members: [m.value for m in members])


class Base(DeclarativeBase):
    pass


# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------
class RoleName(str, enum.Enum):
    STUDENT = "student"
    INSTRUCTOR = "instructor"
    TEACHING_ASSISTANT = "teaching_assistant"
    QUALITY = "quality"
    ADMIN = "admin"


class AccessLevel(str, enum.Enum):
    PUBLIC = "public"
    FACULTY = "faculty"
    DEPARTMENT = "department"
    QUALITY = "quality"
    RESTRICTED = "restricted"  # admin only


class DocumentStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class DocumentType(str, enum.Enum):
    REGULATION = "regulation"
    PROGRAM_SPECIFICATION = "program_specification"
    COURSE_SPECIFICATION = "course_specification"
    COURSE_REPORT = "course_report"
    QUALITY_STANDARD = "quality_standard"
    SURVEY = "survey"
    OTHER = "other"


class MessageRole(str, enum.Enum):
    USER = "user"
    ASSISTANT = "assistant"


class EvidenceStatus(str, enum.Enum):
    SUGGESTED = "suggested"   # proposed by RAG; not yet human-approved
    CONFIRMED = "confirmed"   # human-approved
    REJECTED = "rejected"


class DegreeLevel(str, enum.Enum):
    PHD = "phd"
    MASTERS = "masters"
    BACHELOR = "bachelor"
    OTHER = "other"


class ComplianceStatus(str, enum.Enum):
    MET = "met"
    NOT_MET = "not_met"
    INSUFFICIENT_DATA = "insufficient_data"


# --------------------------------------------------------------------------
# Organization: University -> Faculty -> Department
# --------------------------------------------------------------------------
class University(Base):
    __tablename__ = "universities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    faculties: Mapped[list["Faculty"]] = relationship(back_populates="university")


class Faculty(Base):
    __tablename__ = "faculties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    university_id: Mapped[int] = mapped_column(ForeignKey("universities.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64))

    university: Mapped[University] = relationship(back_populates="faculties")
    departments: Mapped[list["Department"]] = relationship(back_populates="faculty")


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculties.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64))

    faculty: Mapped[Faculty] = relationship(back_populates="departments")


# --------------------------------------------------------------------------
# People: User + Role
# --------------------------------------------------------------------------
class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[RoleName] = mapped_column(enum_type(RoleName), nullable=False, unique=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"Role({self.name.value})"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    university_id: Mapped[int | None] = mapped_column(ForeignKey("universities.id"))
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculties.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    role: Mapped[Role] = relationship()

    @property
    def role_name(self) -> str:
        return self.role.name.value if self.role else RoleName.STUDENT.value


# --------------------------------------------------------------------------
# Auth: AuthCode (OTP) + RefreshToken
# --------------------------------------------------------------------------
class AuthCode(Base):
    __tablename__ = "auth_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)  # HMAC-SHA256, never plaintext
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    requested_ip: Mapped[str | None] = mapped_column(String(64))


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)  # SHA-256 of raw token
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class UserProfile(Base):
    """Extra profile information collected during registration/onboarding."""

    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, unique=True, index=True)
    full_name_ar: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32))
    gender: Mapped[str | None] = mapped_column(String(16))  # male/female
    date_of_birth: Mapped[str | None] = mapped_column(String(20))  # ISO date string
    national_id: Mapped[str | None] = mapped_column(String(32))
    student_id: Mapped[str | None] = mapped_column(String(64))
    employee_id: Mapped[str | None] = mapped_column(String(64))
    faculty_name: Mapped[str | None] = mapped_column(String(255))
    department_name: Mapped[str | None] = mapped_column(String(255))
    academic_year: Mapped[str | None] = mapped_column(String(64))
    level: Mapped[str | None] = mapped_column(String(64))
    section: Mapped[str | None] = mapped_column(String(64))
    address: Mapped[str | None] = mapped_column(String(512))
    city: Mapped[str | None] = mapped_column(String(128))
    governorate: Mapped[str | None] = mapped_column(String(128))
    notes: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship()


class Attachment(Base):
    """User-uploaded chat attachment (file/image). Stored separately from indexed knowledge docs."""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), default="uploaded", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --------------------------------------------------------------------------
# Content: Document, DocumentPage, Chunk
# --------------------------------------------------------------------------
class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    doc_type: Mapped[DocumentType] = mapped_column(enum_type(DocumentType), default=DocumentType.OTHER, nullable=False)
    year: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(8), default="unknown", nullable=False)

    university_id: Mapped[int | None] = mapped_column(ForeignKey("universities.id"))
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculties.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))

    access_level: Mapped[AccessLevel] = mapped_column(enum_type(AccessLevel), default=AccessLevel.PUBLIC, nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(enum_type(DocumentStatus), default=DocumentStatus.UPLOADED, nullable=False)

    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)  # random server-side name
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), default="application/pdf", nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)

    pages: Mapped[list["DocumentPage"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    chunks: Mapped[list["Chunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number", name="uq_page_per_document"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-based
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    language: Mapped[str] = mapped_column(String(8), default="unknown", nullable=False)
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    document: Mapped[Document] = relationship(back_populates="pages")


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (UniqueConstraint("document_id", "page_number", "chunk_index", name="uq_chunk_per_page"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-based; chunks never cross pages
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)  # order within page
    text: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    language: Mapped[str] = mapped_column(String(8), default="unknown", nullable=False)
    chroma_id: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped[Document] = relationship(back_populates="chunks")


# --------------------------------------------------------------------------
# Chat: Conversation, Message, MessageSource
# --------------------------------------------------------------------------
class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), nullable=False, index=True)
    role: Mapped[MessageRole] = mapped_column(enum_type(MessageRole), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    sources: Mapped[list["MessageSource"]] = relationship(back_populates="message", cascade="all, delete-orphan")


class MessageSource(Base):
    __tablename__ = "message_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"), nullable=False, index=True)
    chunk_id: Mapped[int | None] = mapped_column(ForeignKey("chunks.id"))
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    document_title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # whether [n] appeared in answer
    snippet: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # [1], [2], ...

    message: Mapped[Message] = relationship(back_populates="sources")


# --------------------------------------------------------------------------
# Quality: QualityStandard, QualityRequirement, Evidence
# --------------------------------------------------------------------------
class QualityStandard(Base):
    __tablename__ = "quality_standards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(String(32))
    issuer: Mapped[str | None] = mapped_column(String(255))
    year: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    requirements: Mapped[list["QualityRequirement"]] = relationship(back_populates="standard", cascade="all, delete-orphan")


class QualityRequirement(Base):
    __tablename__ = "quality_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    standard_id: Mapped[int] = mapped_column(ForeignKey("quality_standards.id"), nullable=False, index=True)
    code: Mapped[str | None] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(128))
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    standard: Mapped[QualityStandard] = relationship(back_populates="requirements")
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="requirement", cascade="all, delete-orphan")


class Evidence(Base):
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("quality_requirements.id"), nullable=False, index=True)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    chunk_id: Mapped[int | None] = mapped_column(ForeignKey("chunks.id"))
    page_number: Mapped[int | None] = mapped_column(Integer)
    snippet: Mapped[str] = mapped_column(Text, default="", nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[EvidenceStatus] = mapped_column(enum_type(EvidenceStatus), default=EvidenceStatus.SUGGESTED, nullable=False)
    score: Mapped[float | None] = mapped_column(Float)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    requirement: Mapped[QualityRequirement] = relationship(back_populates="evidence")


# --------------------------------------------------------------------------
# Program profiles + compliance (structured training data)
# --------------------------------------------------------------------------
class Program(Base):
    """A study program: duration, credit hours, and its structured children."""

    __tablename__ = "programs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str | None] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    degree: Mapped[str | None] = mapped_column(String(64))
    duration_years: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_credit_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    study_mode: Mapped[str | None] = mapped_column(String(64))
    university_id: Mapped[int | None] = mapped_column(ForeignKey("universities.id"))
    faculty_id: Mapped[int | None] = mapped_column(ForeignKey("faculties.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    courses: Mapped[list["ProgramCourse"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    instructors: Mapped[list["Instructor"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    cohorts: Mapped[list["StudentCohort"]] = relationship(back_populates="program", cascade="all, delete-orphan")


class ProgramCourse(Base):
    __tablename__ = "program_courses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), nullable=False, index=True)
    code: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    credit_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    category: Mapped[str | None] = mapped_column(String(128))
    year_level: Mapped[int | None] = mapped_column(Integer)
    is_practical: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    program: Mapped[Program] = relationship(back_populates="courses")


class Instructor(Base):
    __tablename__ = "instructors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    degree: Mapped[DegreeLevel] = mapped_column(enum_type(DegreeLevel), default=DegreeLevel.OTHER, nullable=False)
    rank: Mapped[str | None] = mapped_column(String(128))
    years_experience: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    publications: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_full_time: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    program: Mapped[Program] = relationship(back_populates="instructors")


class StudentCohort(Base):
    __tablename__ = "student_cohorts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), nullable=False, index=True)
    academic_year: Mapped[str] = mapped_column(String(32), nullable=False)
    enrolled: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    graduated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gpa_avg: Mapped[float | None] = mapped_column(Float)
    pass_rate: Mapped[float | None] = mapped_column(Float)       # 0-100
    attendance_rate: Mapped[float | None] = mapped_column(Float)  # 0-100
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    program: Mapped[Program] = relationship(back_populates="cohorts")


class MinistryRequirement(Base):
    """One configurable ministry rule, e.g. duration_years >= 4."""

    __tablename__ = "ministry_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    metric: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    operator: Mapped[str] = mapped_column(String(8), default=">=", nullable=False)
    threshold: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    threshold_max: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(128))
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    page_number: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ComplianceRun(Base):
    __tablename__ = "compliance_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), nullable=False, index=True)
    overall_status: Mapped[ComplianceStatus] = mapped_column(enum_type(ComplianceStatus), nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    model_probability: Mapped[float | None] = mapped_column(Float)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TrainingSample(Base):
    """Optional user-provided labelled data for the predictive model."""

    __tablename__ = "training_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    features: Mapped[dict] = mapped_column(JSON, nullable=False)
    label: Mapped[int] = mapped_column(Integer, nullable=False)  # 1 compliant, 0 not
    source: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
