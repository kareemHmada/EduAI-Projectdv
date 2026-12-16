"""RBAC + access-control tests (Step 10): can a student ever see a quality-only document?"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.authentication.permissions import (
    can_upload,
    can_view_document,
    chroma_where,
    is_admin,
    sql_visible,
)
from backend.database.models import AccessLevel, Document, DocumentStatus, RoleName
from backend.tests.conftest import make_user


def _doc(db, **kw) -> Document:
    info = db._test  # type: ignore[attr-defined]
    base = dict(
        title="doc",
        sha256=kw.pop("sha256", "x" * 64),
        original_filename="x.pdf",
        stored_filename="x.pdf",
        storage_path="/tmp/x.pdf",
        access_level=AccessLevel.PUBLIC,
        status=DocumentStatus.INDEXED,
        university_id=info["university"].id,
    )
    base.update(kw)
    d = Document(**base)
    db.add(d)
    db.commit()
    return d


@pytest.fixture()
def users(db):
    info = db._test  # type: ignore[attr-defined]
    return {
        "student": make_user(db, RoleName.STUDENT, "student@x", faculty_id=info["faculty"].id, department_id=info["department"].id),
        "instructor": make_user(db, RoleName.INSTRUCTOR, "prof@x", faculty_id=info["faculty"].id, department_id=info["department"].id),
        "quality": make_user(db, RoleName.QUALITY, "quality@x"),
        "admin": make_user(db, RoleName.ADMIN, "admin@x"),
        "other_faculty": make_user(db, RoleName.STUDENT, "other@x", faculty_id=999, department_id=999),
    }


def test_access_level_matrix(db, users):
    info = db._test  # type: ignore[attr-defined]
    docs = {
        AccessLevel.PUBLIC: _doc(db, sha256="a" * 64, access_level=AccessLevel.PUBLIC),
        AccessLevel.FACULTY: _doc(db, sha256="b" * 64, access_level=AccessLevel.FACULTY, faculty_id=info["faculty"].id),
        AccessLevel.DEPARTMENT: _doc(db, sha256="c" * 64, access_level=AccessLevel.DEPARTMENT, faculty_id=info["faculty"].id, department_id=info["department"].id),
        AccessLevel.QUALITY: _doc(db, sha256="d" * 64, access_level=AccessLevel.QUALITY),
        AccessLevel.RESTRICTED: _doc(db, sha256="e" * 64, access_level=AccessLevel.RESTRICTED),
    }
    # student
    assert can_view_document(users["student"], docs[AccessLevel.PUBLIC])
    assert can_view_document(users["student"], docs[AccessLevel.FACULTY])
    assert can_view_document(users["student"], docs[AccessLevel.DEPARTMENT])
    assert not can_view_document(users["student"], docs[AccessLevel.QUALITY])  # student never sees quality-only
    assert not can_view_document(users["student"], docs[AccessLevel.RESTRICTED])
    # student from another faculty
    assert not can_view_document(users["other_faculty"], docs[AccessLevel.FACULTY])
    assert not can_view_document(users["other_faculty"], docs[AccessLevel.DEPARTMENT])
    # instructor (non-quality) does NOT see quality-only
    assert not can_view_document(users["instructor"], docs[AccessLevel.QUALITY])
    # quality sees quality-only + public; not restricted
    assert can_view_document(users["quality"], docs[AccessLevel.QUALITY])
    assert can_view_document(users["quality"], docs[AccessLevel.PUBLIC])
    assert not can_view_document(users["quality"], docs[AccessLevel.RESTRICTED])
    # admin sees everything incl. restricted
    for d in docs.values():
        assert can_view_document(users["admin"], d)
    assert is_admin(users["admin"]) and not is_admin(users["quality"])


def test_sql_visible_matches_python(db, users):
    info = db._test  # type: ignore[attr-defined]
    _doc(db, sha256="a" * 64, access_level=AccessLevel.PUBLIC)
    _doc(db, sha256="b" * 64, access_level=AccessLevel.QUALITY)
    _doc(db, sha256="c" * 64, access_level=AccessLevel.RESTRICTED)
    _doc(db, sha256="d" * 64, access_level=AccessLevel.FACULTY, faculty_id=info["faculty"].id)
    _doc(db, sha256="e" * 64, access_level=AccessLevel.FACULTY, faculty_id=999)
    _doc(db, sha256="f" * 64, access_level=AccessLevel.DEPARTMENT, faculty_id=info["faculty"].id, department_id=info["department"].id)

    def visible_titles(user):
        q = sql_visible(select(Document), user)
        docs = list(db.scalars(q))
        # cross-check python filter agrees
        assert all(can_view_document(user, d) for d in docs)
        return sorted(d.sha256 for d in docs)

    student = visible_titles(users["student"])
    assert "a" * 64 in student and "d" * 64 in student and "f" * 64 in student
    assert "b" * 64 not in student  # quality-only hidden from student
    assert "c" * 64 not in student  # restricted hidden
    assert "e" * 64 not in student  # other faculty hidden
    quality = visible_titles(users["quality"])
    assert "b" * 64 in quality and "c" * 64 not in quality
    admin = visible_titles(users["admin"])
    assert "c" * 64 in admin and "e" * 64 in admin


def test_chroma_where_structure(db, users):
    student = users["student"]
    where = chroma_where(student)
    assert where["$and"][0] == {"status": {"$eq": "indexed"}}
    ors = where["$and"][1]["$or"]
    flat = str(ors)
    assert "public" in flat
    assert "quality" not in flat  # student can't match quality-only
    assert "restricted" not in flat  # never match restricted
    assert str(student.faculty_id) in flat
    # admin: only status filter
    admin_where = chroma_where(users["admin"])
    assert admin_where == {"status": {"$eq": "indexed"}}
    # quality: can match quality-only, not restricted
    q_where = chroma_where(users["quality"])
    assert "quality" in str(q_where) and "restricted" not in str(q_where)


def test_role_based_permissions(db, users):
    assert can_upload(users["instructor"]) and can_upload(users["quality"]) and can_upload(users["admin"])
    assert can_upload(users["student"])
