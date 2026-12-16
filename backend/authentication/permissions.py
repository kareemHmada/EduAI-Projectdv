"""Role-based access control (RBAC) + per-document visibility.

Every document has an access level: public, faculty, department, quality,
restricted (admin only). `permissions.py` turns the user's role, faculty and
department into filters. The rule is applied TWICE on retrieval:
  1. inside ChromaDB (`chroma_where`)
  2. re-checked against PostgreSQL (`sql_visible` + `can_view_document` + status==indexed)
"""
from __future__ import annotations

from sqlalchemy import and_, false, or_
from sqlalchemy.orm import Query

from backend.database.models import AccessLevel, Document, RoleName, User

UPLOAD_ROLES = {
    RoleName.STUDENT.value,
    RoleName.INSTRUCTOR.value,
    RoleName.TEACHING_ASSISTANT.value,
    RoleName.QUALITY.value,
    RoleName.ADMIN.value,
}
QUALITY_ROLES = {RoleName.QUALITY.value, RoleName.ADMIN.value}
ADMIN_ROLES = {RoleName.ADMIN.value}


def role_of(user: User) -> str:
    return user.role_name


def can_upload(user: User) -> bool:
    """Any authenticated active user can upload documents."""
    return role_of(user) in UPLOAD_ROLES


def can_manage_quality(user: User) -> bool:
    """Quality tools (/quality): quality + admin only."""
    return role_of(user) in QUALITY_ROLES


def is_admin(user: User) -> bool:
    return role_of(user) in ADMIN_ROLES


def can_view_document(user: User, doc: Document) -> bool:
    """Single-document visibility check (mirrors `sql_visible` / `chroma_where`)."""
    if is_admin(user):
        return True
    level = doc.access_level.value if isinstance(doc.access_level, AccessLevel) else str(doc.access_level)
    if level == AccessLevel.PUBLIC.value:
        return True
    if level == AccessLevel.RESTRICTED.value:
        return False  # admin only
    if level == AccessLevel.QUALITY.value:
        return role_of(user) == RoleName.QUALITY.value
    if level == AccessLevel.FACULTY.value:
        return doc.faculty_id is not None and user.faculty_id is not None and doc.faculty_id == user.faculty_id
    if level == AccessLevel.DEPARTMENT.value:
        return (
            doc.department_id is not None
            and user.department_id is not None
            and doc.department_id == user.department_id
        )
    return False


def sql_visible(query: Query, user: User) -> Query:
    """Apply permission filter to a `Document` query (second layer, in PostgreSQL)."""
    if is_admin(user):
        return query

    public = Document.access_level == AccessLevel.PUBLIC
    faculty = and_(
        Document.access_level == AccessLevel.FACULTY,
        Document.faculty_id.isnot(None),
        Document.faculty_id == user.faculty_id,
    )
    department = and_(
        Document.access_level == AccessLevel.DEPARTMENT,
        Document.department_id.isnot(None),
        Document.department_id == user.department_id,
    )
    clauses = [public, faculty, department]
    if role_of(user) == RoleName.QUALITY.value:
        clauses.append(Document.access_level == AccessLevel.QUALITY)

    # restricted is admin only; quality-only docs require the quality role.
    return query.filter(or_(*clauses))


def sql_visible_chunks(query, user: User):
    """`sql_visible` for a query rooted at Chunk joined with Document."""
    return sql_visible(query, user)


def chroma_where(user: User) -> dict:
    """Build a ChromaDB `where` filter from role + faculty + department.

    Only indexed chunks are ever searched. `restricted` is never matched for
    non-admins; `quality`-only docs require the quality role. Missing faculty/
    department simply means no match on those clauses.
    """
    status = {"status": {"$eq": "indexed"}}
    if is_admin(user):
        return status

    or_clauses: list[dict] = [{"access_level": {"$eq": AccessLevel.PUBLIC.value}}]

    if user.faculty_id is not None:
        or_clauses.append(
            {"$and": [{"access_level": {"$eq": AccessLevel.FACULTY.value}}, {"faculty_id": {"$eq": user.faculty_id}}]}
        )
    if user.department_id is not None:
        or_clauses.append(
            {
                "$and": [
                    {"access_level": {"$eq": AccessLevel.DEPARTMENT.value}},
                    {"department_id": {"$eq": user.department_id}},
                ]
            }
        )
    if role_of(user) == RoleName.QUALITY.value:
        or_clauses.append({"access_level": {"$eq": AccessLevel.QUALITY.value}})

    # Chroma requires $or/$and lists to have >=2 elements.
    if len(or_clauses) == 1:
        access_filter = or_clauses[0]
    else:
        access_filter = {"$or": or_clauses}
    return {"$and": [status, access_filter]}


def no_access_filter():
    return false()


# --------------------------------------------------------------------------
# Dashboard mapping. The database keeps the canonical role; the app maps it to
# one of the four product dashboards described in the requirements.
# --------------------------------------------------------------------------
def dashboard_role(user: User) -> str:
    role = role_of(user)
    if role == RoleName.INSTRUCTOR.value:
        return "doctor"
    if role == RoleName.TEACHING_ASSISTANT.value:
        return "teaching_assistant"
    if role == RoleName.STUDENT.value:
        return "student"
    return "quality"  # quality + admin share the quality dashboard


def capabilities_for(user: User) -> dict[str, bool]:
    role = role_of(user)
    doctor = role == RoleName.INSTRUCTOR.value
    assistant = role == RoleName.TEACHING_ASSISTANT.value
    student = role == RoleName.STUDENT.value
    quality = role in QUALITY_ROLES
    return {
        "upload_documents": can_upload(user),
        "quality_tools": quality,
        "review_documents": doctor or assistant or quality,
        "create_questions": True,
        "manage_conversations": True,
        "view_students": student is False,
    }


# Re-export for retrieval's second-layer check naming parity with the spec.
sql_visible_filter = sql_visible
