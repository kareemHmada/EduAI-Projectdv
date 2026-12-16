"""End-to-end API tests via FastAPI TestClient (offline hashing + memory store + extractive LLM)."""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database.models import Role, RoleName, University, User
from backend.database.session import get_session_factory
from backend.embeddings.hashing import HashingEmbedding
from backend.main import create_app
from backend.rag.vector_store import InMemoryVectorStore

ADMIN_EMAIL = "admin@university.example"


def make_pdf(text: str) -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def make_docx(text: str) -> bytes:
    import docx

    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        secret_key="test-secret",
        environment="development",
        database_url=f"sqlite:///{tmp_path / 'api.db'}",
        embedding_provider="hashing",
        vector_store="memory",
        llm_provider="extractive",
        upload_dir=str(tmp_path / "uploads"),
        otp_dev_echo=True,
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
    db.add(User(email="doctor@university.example", name="Doctor", role_id=roles[RoleName.INSTRUCTOR].id, university_id=uni.id, is_active=True))
    db.add(User(email="ta@university.example", name="Assistant", role_id=roles[RoleName.TEACHING_ASSISTANT].id, university_id=uni.id, is_active=True))
    db.add(User(email="quality@university.example", name="Quality", role_id=roles[RoleName.QUALITY].id, university_id=uni.id, is_active=True))
    db.commit()
    db.close()

    return TestClient(app)


def login(client: TestClient, email: str) -> str:
    r = client.post("/auth/request-code", json={"email": email})
    assert r.status_code == 200, r.text
    code = r.json()["debug_code"]
    assert code
    r = client.post("/auth/verify", json={"email": email, "code": code})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_health_and_docs(client):
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 200


def test_chat_ui_served(client):
    r = client.get("/app")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "مساعد الجودة الجامعي" in r.text
    assert "/chat/ask" in r.text
    assert "/documents" in r.text
    assert "إضافة ملف" in r.text


def test_compliance_ui_served(client):
    r = client.get("/app")
    assert r.status_code == 200
    for marker in (
        'id="complianceView"',
        'id="programSelect"',
        'id="importKind"',
        'id="evaluateBtn"',
        'id="requirementsList"',
        "/compliance/requirements",
        "بيانات الامتثال",
    ):
        assert marker in r.text, marker


def test_otp_login_flow(client):
    token = login(client, ADMIN_EMAIL)
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["role"] == "admin"
    # unauthorized without token
    assert client.get("/auth/me").status_code == 401
    # wrong code rejected
    r = client.post("/auth/request-code", json={"email": ADMIN_EMAIL})
    assert client.post("/auth/verify", json={"email": ADMIN_EMAIL, "code": "000000"}).status_code == 401


def test_unknown_email_not_revealed(client):
    r = client.post("/auth/request-code", json={"email": "nobody@nowhere.example"})
    assert r.status_code == 200  # same response as known email
    # but verification can't succeed for unknown email
    assert client.post("/auth/verify", json={"email": "nobody@nowhere.example", "code": "123456"}).status_code == 401


def test_student_can_upload(client):
    token = login(client, "stud3@university.example")
    r = client.post(
        "/documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("x.pdf", make_pdf("student upload allowed"), "application/pdf")},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["document"]["status"] == "indexed"

def test_upload_rejects_unsupported_types(client):
    token = login(client, ADMIN_EMAIL)
    r = client.post(
        "/documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("evil.pdf", b"this is not a pdf at all", "application/pdf")},
    )
    assert r.status_code == 415
    # renamed non-pdf
    r = client.post(
        "/documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("notes.txt", b"%PDF-fake", "text/plain")},
    )
    assert r.status_code == 415
    # a ZIP that is not a .docx is still rejected by the extension check
    r = client.post(
        "/documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("archive.zip", b"PK\x03\x04stub", "application/zip")},
    )
    assert r.status_code == 415


def test_upload_and_ask_about_docx(client):
    token = login(client, ADMIN_EMAIL)
    h = {"Authorization": f"Bearer {token}"}
    docx_bytes = make_docx(
        "CS305 Course Specification\n"
        "The final exam weighs 40 percent of the total grade.\n"
        "The minimum attendance requirement is 75 percent."
    )
    r = client.post(
        "/documents",
        headers=h,
        files={
            "file": (
                "cs305_spec.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "CS305 Word Specification", "doc_type": "course_specification", "access_level": "public"},
    )
    assert r.status_code == 201, r.text
    doc = r.json()["document"]
    assert doc["status"] == "indexed"
    assert doc["mime_type"].endswith("wordprocessingml.document")
    assert doc["page_count"] >= 1 and doc["chunk_count"] >= 1

    ask = client.post("/chat/ask", headers=h, json={"question": "What is the final exam weight?"})
    assert ask.status_code == 200, ask.text
    body = ask.json()
    assert body["sources"], body
    assert body["sources"][0]["document_title"] == "CS305 Word Specification"
    assert "40" in body["answer"]


def test_upload_dedup_and_chat_citations(client):
    token = login(client, ADMIN_EMAIL)
    h = {"Authorization": f"Bearer {token}"}
    pdf = make_pdf("The minimum graduation requirement is 120 credit hours. Students must complete all mandatory courses.")
    r = client.post("/documents", headers=h, files={"file": ("reg.pdf", pdf, "application/pdf")}, data={"title": "University Regulations", "doc_type": "regulation", "access_level": "public"})
    assert r.status_code == 201, r.text
    doc = r.json()["document"]
    assert doc["status"] == "indexed" and doc["page_count"] == 1 and doc["chunk_count"] >= 1

    # duplicate sha256 -> 409
    r2 = client.post("/documents", headers=h, files={"file": ("copy.pdf", pdf, "application/pdf")}, data={"access_level": "public"})
    assert r2.status_code == 409

    # chat: cited answer
    ask = client.post("/chat/ask", headers=h, json={"question": "What is the minimum graduation requirement?"})
    assert ask.status_code == 200, ask.text
    body = ask.json()
    assert body["llm_called"] is True
    assert body["sources"], body
    src = body["sources"][0]
    assert src["document_title"] == "University Regulations" and src["page_number"] == 1
    conv_id = body["conversation_id"]

    # history persisted with sources
    msgs = client.get(f"/conversations/{conv_id}/messages", headers=h).json()
    assert len(msgs) == 2
    assistant = [m for m in msgs if m["role"] == "assistant"][0]
    assert assistant["sources"], assistant

    # conversation ownership
    student = login(client, "student@university.example")
    r = client.post("/chat/ask", headers={"Authorization": f"Bearer {student}"}, json={"question": "hi", "conversation_id": conv_id})
    assert r.status_code == 403


def test_unknown_question_returns_not_enough_info(client):
    token = login(client, ADMIN_EMAIL)
    ask = client.post("/chat/ask", headers={"Authorization": f"Bearer {token}"}, json={"question": "zzz qqq unrelated xyzzy"})
    assert ask.status_code == 200
    body = ask.json()
    assert body["not_enough_information"] is True
    assert body["llm_called"] is False
    assert body["answer"] == "not enough information in the documents available to you."


def test_quality_requires_quality_role(client):
    student = login(client, "student@university.example")
    assert client.get("/quality/gaps", headers={"Authorization": f"Bearer {student}"}).status_code == 403
    admin = login(client, ADMIN_EMAIL)
    h = {"Authorization": f"Bearer {admin}"}
    assert client.get("/quality/gaps", headers=h).status_code == 200
    # create a standard + requirement, check gaps, suggest evidence
    r = client.post("/quality/standards", headers=h, json={"title": "Accreditation Standard", "code": "STD-1"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    r = client.post(f"/quality/standards/{sid}/requirements", headers=h, json={"code": "R1", "text": "The university must publish graduation requirements."})
    assert r.status_code == 201
    rid = r.json()["id"]
    gaps = client.get("/quality/gaps", headers=h).json()
    assert gaps["coverage"]["total_requirements"] == 1
    assert gaps["coverage"]["requirements_without_confirmed_evidence"] == 1
    assert gaps["gaps"][0]["requirement_id"] == rid
    # suggest-evidence (no documents -> empty suggestions)
    r = client.post(f"/quality/requirements/{rid}/suggest-evidence", headers=h, json={})
    assert r.status_code == 200 and r.json()["human_approval_required"] is True


ROLE_CASES = [
    ("student@university.example", "student", "student", True, False),
    ("doctor@university.example", "instructor", "doctor", True, False),
    ("ta@university.example", "teaching_assistant", "teaching_assistant", True, False),
    ("quality@university.example", "quality", "quality", True, True),
    (ADMIN_EMAIL, "admin", "quality", True, True),
]


def test_auth_returns_server_derived_role_and_dashboard(client):
    assert {case[1] for case in ROLE_CASES} == {
        "student",
        "instructor",
        "teaching_assistant",
        "quality",
        "admin",
    }

    for email, role, dashboard, can_upload, quality_tools in ROLE_CASES:
        r = client.post("/auth/request-code", json={"email": email})
        assert r.status_code == 200, r.text
        code = r.json()["debug_code"]

        # The mobile client uses /auth/verify-code; /auth/verify stays as an alias.
        r = client.post("/auth/verify-code", json={"email": email, "code": code})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["user"]["role"] == role, body
        assert body["user"]["dashboard"] == dashboard, body
        assert body["dashboard"] == dashboard, body
        caps = body["user"]["capabilities"]
        assert caps["upload_documents"] is can_upload, body
        assert caps["quality_tools"] is quality_tools, body

        token = body["access_token"]
        me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200, me.text
        assert me.json()["role"] == role
        assert me.json()["dashboard"] == dashboard
        assert me.json()["capabilities"] == caps

        refreshed = client.post("/auth/refresh", json={"refresh_token": body["refresh_token"]})
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()["user"]["dashboard"] == dashboard


def _sse_events(text: str) -> list[tuple[str, dict]]:
    import json

    events: list[tuple[str, dict]] = []
    name = "message"
    data: list[str] = []
    for line in text.splitlines() + [""]:
        if not line:
            if data:
                events.append((name, json.loads("\n".join(data))))
            name, data = "message", []
        elif line.startswith("event:"):
            name = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data.append(line[len("data:") :].strip())
    return events


def test_chat_stream_emits_events_and_persists_history(client):
    token = login(client, ADMIN_EMAIL)
    h = {"Authorization": f"Bearer {token}"}
    pdf = make_pdf("The final exam weighs 40 percent of the total grade for CS305.")
    r = client.post(
        "/documents",
        headers=h,
        files={"file": ("cs305.pdf", pdf, "application/pdf")},
        data={"title": "CS305 Stream Spec", "doc_type": "course_specification", "access_level": "public"},
    )
    assert r.status_code == 201, r.text

    stream = client.post(
        "/chat/ask/stream",
        headers=h,
        json={"question": "What is the final exam weight?"},
    )
    assert stream.status_code == 200, stream.text
    assert stream.headers["content-type"].startswith("text/event-stream")

    events = _sse_events(stream.text)
    names = [name for name, _ in events]
    assert names[0] == "start", names
    assert "sources" in names and "delta" in names and names[-1] == "done", names
    assert "error" not in names, events

    done = dict(events)["done"]
    assert done["conversation_id"] > 0
    assert done["sources"] and done["sources"][0]["document_title"] == "CS305 Stream Spec"
    assert "40" in done["answer"]
    assert done["citations_valid"] is True

    # The streamed answer is persisted exactly like the JSON endpoint.
    msgs = client.get(f"/conversations/{done['conversation_id']}/messages", headers=h)
    assert msgs.status_code == 200, msgs.text
    body = msgs.json()
    assert len(body) == 2
    assistant = body[1]
    assert assistant["role"] == "assistant"
    assert assistant["content"] == done["answer"]
    assert assistant["sources"] and assistant["sources"][0]["source_index"] == 1
    assert assistant["not_enough_information"] is False
    assert assistant["grounded"] is True

    # A follow-up can continue the same conversation through the stream.
    follow = client.post(
        "/chat/ask/stream",
        headers=h,
        json={"question": "And what about attendance?", "conversation_id": done["conversation_id"]},
    )
    assert follow.status_code == 200, follow.text
    follow_events = _sse_events(follow.text)
    start = dict(follow_events)["start"]
    assert start["conversation_id"] == done["conversation_id"]
    assert follow_events[-1][0] == "done"


def test_chat_stream_rejects_foreign_or_missing_conversation(client):
    admin = login(client, ADMIN_EMAIL)
    r = client.post(
        "/chat/ask/stream",
        headers={"Authorization": f"Bearer {admin}"},
        json={"question": "hello"},
    )
    assert r.status_code == 200, r.text
    conversation_id = dict(_sse_events(r.text))["start"]["conversation_id"]

    student = login(client, "student@university.example")
    foreign = client.post(
        "/chat/ask/stream",
        headers={"Authorization": f"Bearer {student}"},
        json={"question": "hello", "conversation_id": conversation_id},
    )
    assert foreign.status_code == 403, foreign.text

    missing = client.post(
        "/chat/ask/stream",
        headers={"Authorization": f"Bearer {student}"},
        json={"question": "hello", "conversation_id": 999999},
    )
    assert missing.status_code == 404, missing.text

    unauthenticated = client.post("/chat/ask/stream", json={"question": "hello"})
    assert unauthenticated.status_code == 401


def test_delete_conversation_requires_ownership_and_cascades(client):
    admin = login(client, ADMIN_EMAIL)
    h = {"Authorization": f"Bearer {admin}"}
    conv = client.post("/conversations", headers=h)
    assert conv.status_code == 201, conv.text
    conversation_id = conv.json()["id"]

    # A different user cannot delete it.
    student = login(client, "student@university.example")
    foreign = client.delete(f"/conversations/{conversation_id}", headers={"Authorization": f"Bearer {student}"})
    assert foreign.status_code == 403, foreign.text

    missing = client.delete("/conversations/999999", headers=h)
    assert missing.status_code == 404, missing.text

    # The owner can delete it; messages and sources go with it.
    deleted = client.delete(f"/conversations/{conversation_id}", headers=h)
    assert deleted.status_code == 204, deleted.text
    assert client.get(f"/conversations/{conversation_id}/messages", headers=h).status_code == 404
    assert conversation_id not in [c["id"] for c in client.get("/conversations", headers=h).json()]
