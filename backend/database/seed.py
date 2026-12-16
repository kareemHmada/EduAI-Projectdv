"""Seed: roles, a demo university (faculty + department), and the first admin.

Passwordless — no passwords are created. After seeding, request a one-time
code for the admin email (POST /auth/request-code); in development set
OTP_DEV_ECHO=true or read the code from the server log.

Run:  python -m backend.database.seed
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import select

from backend.config import get_settings
from backend.database.models import Department, Faculty, Role, RoleName, University, User
from backend.database.session import get_session_factory, init_engine
from backend.database.init_db import init_db

ROLES = [
    RoleName.STUDENT,
    RoleName.INSTRUCTOR,
    RoleName.TEACHING_ASSISTANT,
    RoleName.QUALITY,
    RoleName.ADMIN,
]

DEMO_USERS = [
    (RoleName.STUDENT, "student@university.example", "Demo Student"),
    (RoleName.INSTRUCTOR, "doctor@university.example", "Demo Doctor"),
    (RoleName.TEACHING_ASSISTANT, "ta@university.example", "Demo Teaching Assistant"),
    (RoleName.QUALITY, "quality@university.example", "Demo Quality Officer"),
]


def seed(admin_email: str | None = None, admin_name: str | None = None, demo_users: bool = False) -> dict:
    settings = get_settings()
    admin_email = (admin_email or settings.admin_email or os.environ.get("ADMIN_EMAIL", "admin@university.example")).strip().lower()
    admin_name = admin_name or settings.admin_name or "System Admin"

    init_engine(settings)
    init_db(settings)
    db = get_session_factory()()
    try:
        # roles
        roles: dict[RoleName, Role] = {}
        for role_name in ROLES:
            role = db.scalar(select(Role).where(Role.name == role_name))
            if role is None:
                role = Role(name=role_name)
                db.add(role)
                db.flush()
            roles[role_name] = role

        # demo university -> faculty -> department
        university = db.scalar(select(University).where(University.code == "DEMO"))
        if university is None:
            university = University(name="Demo University", code="DEMO")
            db.add(university)
            db.flush()
        faculty = db.scalar(select(Faculty).where(Faculty.university_id == university.id, Faculty.code == "ENG"))
        if faculty is None:
            faculty = Faculty(university_id=university.id, name="Faculty of Engineering", code="ENG")
            db.add(faculty)
            db.flush()
        department = db.scalar(select(Department).where(Department.faculty_id == faculty.id, Department.code == "CS"))
        if department is None:
            department = Department(faculty_id=faculty.id, name="Computer Science", code="CS")
            db.add(department)
            db.flush()

        # first admin
        admin = db.scalar(select(User).where(User.email == admin_email))
        if admin is None:
            admin = User(
                email=admin_email,
                name=admin_name,
                role_id=roles[RoleName.ADMIN].id,
                university_id=university.id,
                is_active=True,
            )
            db.add(admin)

        created_demo_users: list[str] = []
        if demo_users:
            for role_name, email, name in DEMO_USERS:
                user = db.scalar(select(User).where(User.email == email))
                if user is None:
                    db.add(
                        User(
                            email=email,
                            name=name,
                            role_id=roles[role_name].id,
                            university_id=university.id,
                            faculty_id=faculty.id,
                            department_id=department.id,
                            is_active=True,
                        )
                    )
                    created_demo_users.append(email)

        db.commit()
        return {
            "admin_email": admin_email,
            "university_id": university.id,
            "faculty_id": faculty.id,
            "department_id": department.id,
            "roles": [r.value for r in ROLES],
            "demo_users": created_demo_users,
        }
    finally:
        db.close()


if __name__ == "__main__":
    result = seed(demo_users="--demo-users" in sys.argv[1:])
    print("Seeded:", result)
