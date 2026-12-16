"""Shared fixtures: in-memory SQLite, roles, users, settings."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.config import Settings
from backend.database.models import (
    AccessLevel,
    Base,
    Department,
    Faculty,
    Role,
    RoleName,
    University,
    User,
)


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        secret_key="test-secret-key",
        environment="development",
        embedding_provider="hashing",
        vector_store="memory",
        llm_provider="extractive",
        chunk_size=800,
        chunk_overlap=120,
        top_k=5,
        min_relevance=0.35,
    )


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    _seed_minimal(session)
    yield session
    session.close()


def _seed_minimal(db: Session) -> None:
    roles = {name: Role(name=name) for name in RoleName}
    for r in roles.values():
        db.add(r)
    db.flush()
    uni = University(name="Demo University", code="DEMO")
    db.add(uni)
    db.flush()
    faculty = Faculty(university_id=uni.id, name="Engineering", code="ENG")
    db.add(faculty)
    db.flush()
    dept = Department(faculty_id=faculty.id, name="Computer Science", code="CS")
    db.add(dept)
    db.flush()
    db._test = {"roles": roles, "university": uni, "faculty": faculty, "department": dept}  # type: ignore[attr-defined]
    db.commit()


def make_user(db: Session, role: RoleName, email: str, faculty_id=None, department_id=None, university_id=None) -> User:
    info = db._test  # type: ignore[attr-defined]
    user = User(
        email=email,
        name=email.split("@")[0],
        role_id=info["roles"][role].id,
        faculty_id=faculty_id,
        department_id=department_id,
        university_id=university_id if university_id is not None else info["university"].id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
