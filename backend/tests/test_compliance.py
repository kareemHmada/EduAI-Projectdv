"""Structured program data + ministry compliance + predictive model tests."""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from backend.chat.service import ask
from backend.compliance import questions, service
from backend.compliance.importers import import_file
from backend.compliance.metrics import compute_metrics
from backend.config import Settings
from backend.database.models import (
    ComplianceStatus,
    DegreeLevel,
    Instructor,
    Program,
    ProgramCourse,
    Role,
    RoleName,
    StudentCohort,
    University,
    User,
)
from backend.database.session import get_session_factory
from backend.embeddings.hashing import HashingEmbedding
from backend.main import create_app
from backend.rag.prompts import NOT_ENOUGH_INFO
from backend.rag.vector_store import InMemoryVectorStore
from backend.tests.conftest import make_user

ADMIN_EMAIL = "admin@university.example"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
@pytest.fixture()
def compliance_settings(tmp_path) -> Settings:
    """Settings that never train or load the real model, so tests stay fast."""
    return Settings(
        secret_key="test-secret-key-for-compliance-tests-1234567890",
        environment="development",
        embedding_provider="hashing",
        vector_store="memory",
        llm_provider="extractive",
        compliance_model_path=str(tmp_path / "models" / "compliance.joblib"),
        compliance_model_auto_train=False,
    )


def _full_program(db, name: str = "BCS") -> Program:
    info = db._test  # type: ignore[attr-defined]
    program = Program(
        code=name,
        name=f"Bachelor of Computer Science ({name})",
        degree="bachelor",
        duration_years=4,
        total_credit_hours=140,
        study_mode="full-time",
        university_id=info["university"].id,
        faculty_id=info["faculty"].id,
        department_id=info["department"].id,
    )
    db.add(program)
    db.flush()
    db.add_all(
        [
            ProgramCourse(program_id=program.id, code="CS101", title="Programming", credit_hours=4, is_practical=True),
            ProgramCourse(program_id=program.id, code="CS102", title="Algorithms", credit_hours=3),
            ProgramCourse(program_id=program.id, code="CS103", title="Databases", credit_hours=3, is_practical=True),
        ]
    )
    db.add_all(
        [
            Instructor(program_id=program.id, name="Dr. A", degree=DegreeLevel.PHD, is_full_time=True, years_experience=12, publications=6),
            Instructor(program_id=program.id, name="Dr. B", degree=DegreeLevel.PHD, is_full_time=True, years_experience=8, publications=4),
            Instructor(program_id=program.id, name="M. C", degree=DegreeLevel.MASTERS, is_full_time=False, years_experience=3, publications=1),
        ]
    )
    db.add(
        StudentCohort(
            program_id=program.id,
            academic_year="2025/2026",
            enrolled=30,
            graduated=24,
            gpa_avg=3.1,
            pass_rate=80,
            attendance_rate=85,
        )
    )
    db.commit()
    db.refresh(program)
    return program


def _minimal_program(db, name: str = "MIN") -> Program:
    info = db._test  # type: ignore[attr-defined]
    program = Program(
        code=name,
        name="Minimal Program",
        degree="bachelor",
        duration_years=3,
        total_credit_hours=100,
        university_id=info["university"].id,
    )
    db.add(program)
    db.commit()
    db.refresh(program)
    return program


# --------------------------------------------------------------------------
# metrics
# --------------------------------------------------------------------------
def test_compute_metrics_from_structured_rows(db):
    program = _full_program(db)
    m = compute_metrics(program)

    assert m.values["duration_years"] == 4
    assert m.values["total_credit_hours"] == 140
    assert round(m.values["phd_ratio"], 2) == 66.67
    assert m.values["student_faculty_ratio"] == 10.0
    assert m.values["pass_rate"] == 80.0
    assert m.values["attendance_rate"] == 85.0
    assert m.values["graduation_rate"] == 80.0
    assert round(m.values["practical_ratio"], 2) == round(100 * 7 / 140, 2)
    assert m.values["courses_count"] == 3.0
    assert round(m.values["full_time_ratio"], 2) == 66.67
    assert m.course_count == 3 and m.instructor_count == 3 and m.cohort_count == 1


def test_compute_metrics_missing_data_is_none_not_zero(db):
    program = _minimal_program(db)
    m = compute_metrics(program)
    assert m.values["duration_years"] == 3
    assert m.values["phd_ratio"] is None
    assert m.values["student_faculty_ratio"] is None
    assert m.values["pass_rate"] is None
    assert m.values["graduation_rate"] is None


# --------------------------------------------------------------------------
# rule engine
# --------------------------------------------------------------------------
def test_rule_engine_marks_met_not_met_and_insufficient(db, compliance_settings):
    full = _full_program(db)
    evaluation = service.evaluate_program(
        db, full.id, settings=compliance_settings, persist=False, train_model_if_missing=False
    )
    by_metric = {r["metric"]: r for r in evaluation["requirements"]}
    assert len(by_metric) == 8
    assert all(r["status"] == "met" for r in evaluation["requirements"]), evaluation["requirements"]
    assert evaluation["overall_status"] == "met"
    assert evaluation["score"] == 100.0
    assert evaluation["model_probability"] is None  # no model, auto-train disabled

    minimal = _minimal_program(db)
    evaluation = service.evaluate_program(
        db, minimal.id, settings=compliance_settings, persist=False, train_model_if_missing=False
    )
    by_metric = {r["metric"]: r for r in evaluation["requirements"]}
    assert by_metric["duration_years"]["status"] == "not_met"
    assert by_metric["total_credit_hours"]["status"] == "not_met"
    assert by_metric["phd_ratio"]["status"] == "insufficient_data"
    assert by_metric["pass_rate"]["status"] == "insufficient_data"
    assert evaluation["overall_status"] == "not_met"
    assert evaluation["counts"]["insufficient_data"] >= 1


def test_evaluate_persists_run_history(db, compliance_settings):
    program = _full_program(db)
    evaluation = service.evaluate_program(
        db, program.id, settings=compliance_settings, persist=True, train_model_if_missing=False
        )
    assert evaluation["run_id"]
    rows = service.evaluate_program(
        db, program.id, settings=compliance_settings, persist=True, train_model_if_missing=False
    )
    assert rows["run_id"] > evaluation["run_id"]


# --------------------------------------------------------------------------
# natural-language routing
# --------------------------------------------------------------------------
def test_compliance_question_detection_is_conservative():
    assert questions.is_compliance_question("هل مدة الدراسة مستوفية لمتطلبات الوزارة؟")
    assert questions.is_compliance_question("Is the program compliant with ministry requirements?")
    assert questions.is_compliance_question("هل البرنامج مستوفي؟")
    # Normal document questions must stay on the RAG path.
    assert not questions.is_compliance_question("What is the minimum graduation requirement?")
    assert not questions.is_compliance_question("كم عدد الساعات المعتمدة في البرنامج؟")


def test_detect_metric_arabic_and_english():
    assert questions.detect_metric("هل مدة الدراسة كافية؟") == "duration_years"
    assert questions.detect_metric("ما نسبة الدكتوراه؟") == "phd_ratio"
    assert questions.detect_metric("What is the student pass rate?") == "pass_rate"


def test_format_answer_lists_gaps_in_arabic(db, compliance_settings):
    program = _minimal_program(db)
    evaluation = service.evaluate_program(
        db, program.id, settings=compliance_settings, persist=False, train_model_if_missing=False
    )
    text = service.format_answer(evaluation, metric=None, language="ar")
    assert program.name in text
    assert "غير مستوفٍ" in text
    assert "بيانات غير كافية" in text


# --------------------------------------------------------------------------
# CSV / Excel import
# --------------------------------------------------------------------------
def test_import_structured_csv_files_is_idempotent(db, tmp_path):
    admin = make_user(db, RoleName.ADMIN, "importer@x")

    program_csv = tmp_path / "program.csv"
    program_csv.write_text(
        "اسم البرنامج,كود,مدة الدراسة,الساعات المعتمدة\n"
        "Bachelor of Information Systems,BIS,4,132\n",
        encoding="utf-8",
    )
    report = import_file(db, program_csv, "program", created_by=admin.id)
    assert report["created"] == 1

    program = db.query(Program).filter(Program.code == "BIS").one()
    assert program.duration_years == 4 and program.total_credit_hours == 132

    courses_csv = tmp_path / "courses.csv"
    courses_csv.write_text(
        "اسم المقرر,كود المقرر,الساعات المعتمدة,هل عملي\n"
        "Networks,IS201,4,نظري\n"
        "Database Lab,IS202,2,عملي\n",
        encoding="utf-8",
    )
    first = import_file(db, courses_csv, "courses", program_id=program.id)
    assert first == {**first, "created": 2, "updated": 0}
    second = import_file(db, courses_csv, "courses", program_id=program.id)
    assert second["created"] == 0 and second["updated"] == 2
    rows = db.query(ProgramCourse).filter(ProgramCourse.program_id == program.id).all()
    assert len(rows) == 2
    assert sum(1 for r in rows if r.is_practical) == 1

    instructors_csv = tmp_path / "instructors.csv"
    instructors_csv.write_text(
        "الاسم,الدرجة العلمية,سنوات الخبرة,عدد الأبحاث,بدوام كامل\n"
        "Dr. X,دكتوراه,10,5,نعم\n"
        "Dr. Y,ماجستير,4,1,لا\n",
        encoding="utf-8",
    )
    report = import_file(db, instructors_csv, "instructors", program_id=program.id)
    assert report["created"] == 2
    staff = db.query(Instructor).filter(Instructor.program_id == program.id).all()
    assert {s.degree for s in staff} == {DegreeLevel.PHD, DegreeLevel.MASTERS}
    assert sum(1 for s in staff if s.is_full_time) == 1

    students_csv = tmp_path / "students.csv"
    students_csv.write_text(
        "العام الدراسي,عدد الطلاب,عدد المتخرجين,متوسط المعدل,نسبة النجاح,نسبة الحضور\n"
        "2025/2026,40,32,3.2,82,88\n",
        encoding="utf-8",
    )
    report = import_file(db, students_csv, "students", program_id=program.id)
    assert report["created"] == 1
    cohort = db.query(StudentCohort).filter(StudentCohort.program_id == program.id).one()
    assert cohort.enrolled == 40 and cohort.graduated == 32
    assert cohort.pass_rate == 82 and cohort.attendance_rate == 88


def test_import_rejects_unknown_kind_and_required_column(db, tmp_path):
    with pytest.raises(ValueError):
        import_file(db, tmp_path / "x.csv", "unknown")
    bad = tmp_path / "bad.csv"
    bad.write_text("foo,bar\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        import_file(db, bad, "courses", program_id=1)


# --------------------------------------------------------------------------
# chat integration
# --------------------------------------------------------------------------
def test_chat_routes_compliance_question_to_structured_engine(db, compliance_settings):
    _full_program(db)
    user = make_user(db, RoleName.ADMIN, "quality@x")
    store = InMemoryVectorStore()

    conversation, result, _ = ask(
        db,
        user,
        "هل البرنامج مستوفي متطلبات الوزارة؟",
        conversation_id=None,
        store=store,
        embeddings=HashingEmbedding(),
        settings=compliance_settings,
    )
    assert result.llm == "compliance-engine"
    assert result.llm_called is False
    assert result.sources == []
    assert "مستوف" in result.answer
    assert conversation.id is not None


def test_chat_keeps_normal_question_on_rag_path(db, compliance_settings):
    user = make_user(db, RoleName.ADMIN, "quality2@x")
    store = InMemoryVectorStore()  # empty knowledge base
    _, result, _ = ask(
        db,
        user,
        "What is the minimum graduation requirement?",
        conversation_id=None,
        store=store,
        embeddings=HashingEmbedding(),
        settings=compliance_settings,
    )
    assert result.llm != "compliance-engine"
    assert result.answer == NOT_ENOUGH_INFO


def test_chat_compliance_without_program_data_explains_how_to_add(db, compliance_settings):
    user = make_user(db, RoleName.ADMIN, "quality3@x")
    _, result, _ = ask(
        db,
        user,
        "هل البرنامج مستوفي متطلبات الوزارة؟",
        conversation_id=None,
        store=InMemoryVectorStore(),
        embeddings=HashingEmbedding(),
        settings=compliance_settings,
    )
    assert result.llm == "compliance-engine"
    assert result.not_enough_information is True
    assert "بيانات" in result.answer


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------
@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        secret_key="test-secret-key-for-compliance-api-1234567890",
        environment="development",
        database_url=f"sqlite:///{tmp_path / 'api.db'}",
        embedding_provider="hashing",
        vector_store="memory",
        llm_provider="extractive",
        upload_dir=str(tmp_path / "uploads"),
        otp_dev_echo=True,
        compliance_model_path=str(tmp_path / "models" / "compliance.joblib"),
        compliance_model_auto_train=False,
    )
    app = create_app(settings, vector_store=InMemoryVectorStore(), embeddings=HashingEmbedding(), create_tables=True)

    db = get_session_factory()()
    roles = {n: Role(name=n) for n in RoleName}
    for r in roles.values():
        db.add(r)
    db.flush()
    uni = University(name="Demo University", code="DEMO")
    db.add(uni)
    db.flush()
    db.add(User(email=ADMIN_EMAIL, name="Admin", role_id=roles[RoleName.ADMIN].id, university_id=uni.id, is_active=True))
    db.add(User(email="student@university.example", name="Student", role_id=roles[RoleName.STUDENT].id, university_id=uni.id, is_active=True))
    db.commit()
    db.close()
    return TestClient(app)


def _login(client: TestClient, email: str) -> dict[str, str]:
    r = client.post("/auth/request-code", json={"email": email})
    assert r.status_code == 200, r.text
    code = r.json()["debug_code"]
    r = client.post("/auth/verify", json={"email": email, "code": code})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _seed_program_via_api(client, headers) -> int:
    r = client.post(
        "/programs",
        headers=headers,
        json={"name": "Bachelor of Computer Science", "code": "BCS", "duration_years": 4, "total_credit_hours": 140},
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    for payload in (
        {"title": "Programming", "code": "CS101", "credit_hours": 4, "is_practical": True},
        {"title": "Algorithms", "code": "CS102", "credit_hours": 3},
    ):
        assert client.post(f"/programs/{pid}/courses", headers=headers, json=payload).status_code == 201
    for payload in (
        {"name": "Dr. A", "degree": "phd", "is_full_time": True, "years_experience": 12, "publications": 6},
        {"name": "Dr. B", "degree": "phd", "is_full_time": True, "years_experience": 8, "publications": 4},
        {"name": "M. C", "degree": "masters", "is_full_time": False, "years_experience": 3, "publications": 1},
    ):
        assert client.post(f"/programs/{pid}/instructors", headers=headers, json=payload).status_code == 201
    assert client.post(
        f"/programs/{pid}/cohorts",
        headers=headers,
        json={"academic_year": "2025/2026", "enrolled": 30, "graduated": 24, "gpa_avg": 3.1, "pass_rate": 80, "attendance_rate": 85},
    ).status_code == 201
    return pid


def test_api_program_lifecycle_and_evaluation(client):
    headers = _login(client, ADMIN_EMAIL)
    pid = _seed_program_via_api(client, headers)

    r = client.get(f"/programs/{pid}/compliance", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["overall_status"] == "met"
    assert body["score"] == 100.0
    assert len(body["requirements"]) == 8
    assert body["model_probability"] is None

    r = client.get("/compliance/requirements", headers=headers)
    assert r.status_code == 200 and len(r.json()) == 8

    # Tighten a rule and see the status change.
    phd = next(x for x in r.json() if x["metric"] == "phd_ratio")
    assert client.patch(
        f"/compliance/requirements/{phd['id']}",
        headers=headers,
        json={"threshold": 90},
    ).status_code == 200
    body = client.get(f"/programs/{pid}/compliance", headers=headers).json()
    assert next(x for x in body["requirements"] if x["metric"] == "phd_ratio")["status"] == "not_met"


def test_api_compliance_ask_arabic(client):
    headers = _login(client, ADMIN_EMAIL)
    _seed_program_via_api(client, headers)

    r = client.post(
        "/compliance/ask",
        headers=headers,
        json={"question": "هل البرنامج مستوفي متطلبات الوزارة؟"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["overall_status"] in ("met", "not_met", "insufficient_data")
    assert "Bachelor of Computer Science" in body["answer"]
    assert body["metric"] is None

    r = client.post(
        "/compliance/ask",
        headers=headers,
        json={"question": "هل نسبة الدكتوراه مستوفية لمتطلبات الوزارة؟"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["metric"] == "phd_ratio"
    assert len(body["requirements"]) == 1
    assert body["requirements"][0]["metric"] == "phd_ratio"


def test_api_student_cannot_use_compliance(client):
    headers = _login(client, "student@university.example")
    assert client.get("/programs", headers=headers).status_code == 403
    assert client.get("/compliance/requirements", headers=headers).status_code == 403


def test_api_import_and_train_model(client):
    headers = _login(client, ADMIN_EMAIL)
    pid = _seed_program_via_api(client, headers)

    courses = "اسم المقرر,كود المقرر,الساعات المعتمدة\nOperating Systems,CS201,3\n"
    r = client.post(
        "/programs/import",
        headers=headers,
        files={"file": ("courses.csv", io.BytesIO(courses.encode("utf-8")), "text/csv")},
        data={"kind": "courses", "program_id": str(pid)},
    )
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 1

    before = client.get("/compliance/model", headers=headers).json()
    assert before["available"] is False

    r = client.post("/compliance/model/train", headers=headers, data={"samples": "300"})
    assert r.status_code == 200, r.text
    trained = r.json()
    assert trained["trained"] is True
    assert trained["metadata"]["samples"] == 300
    assert trained["metadata"]["source"] == "synthetic-default-rules"

    after = client.get("/compliance/model", headers=headers).json()
    assert after["available"] is True
    assert after["samples"] == 300

    body = client.get(f"/programs/{pid}/compliance", headers=headers).json()
    assert body["model_probability"] is not None
    assert 0.0 <= body["model_probability"] <= 1.0


def test_api_train_model_from_labelled_csv(client):
    headers = _login(client, ADMIN_EMAIL)
    features = [
        "duration_years",
        "total_credit_hours",
        "phd_ratio",
        "student_faculty_ratio",
        "pass_rate",
        "avg_gpa",
        "attendance_rate",
        "practical_ratio",
        "graduation_rate",
        "courses_count",
        "full_time_ratio",
        "avg_experience_years",
        "publications_per_instructor",
    ]
    lines = [",".join(features + ["compliant"])]
    for i in range(60):
        good = i % 2 == 0
        values = [
            "4" if good else "3",
            "140" if good else "100",
            "70" if good else "30",
            "12" if good else "45",
            "85" if good else "55",
            "3.2" if good else "2.1",
            "88" if good else "60",
            "30" if good else "10",
            "80" if good else "40",
            "40",
            "80" if good else "40",
            "10" if good else "3",
            "5" if good else "1",
        ]
        lines.append(",".join(values + (["1"] if good else ["0"])))
    csv_text = "\n".join(lines) + "\n"

    r = client.post(
        "/compliance/model/train",
        headers=headers,
        files={"file": ("training.csv", io.BytesIO(csv_text.encode("utf-8")), "text/csv")},
    )
    assert r.status_code == 200, r.text
    meta = r.json()["metadata"]
    assert meta["samples"] == 60
    assert meta["source"] == "csv:training.csv"
    assert meta["accuracy"] is not None

    info = client.get("/compliance/model", headers=headers).json()
    assert info["available"] is True and info["source"] == "csv:training.csv"
