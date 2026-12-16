"""Live end-to-end smoke test against the real FastAPI app.

Starts the app in a child process with OTP dev echo enabled (only for this
process), logs in as the seeded admin, uploads the sample PDFs, and asks one
Arabic + one English question through the real HTTP API.

Requires real embeddings (BGE-M3 weights cached or downloadable) and a
configured LLM in `.env`. No secrets are printed.

Run:  python scripts/live_smoke.py
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.config import get_settings  # noqa: E402

SAMPLES = [
    ROOT / "samples" / "university_regulations_ar.pdf",
    ROOT / "samples" / "university_regulations_en.pdf",
]
QUESTIONS = [
    ("ar", "كم ساعة معتمدة مطلوبة للتخرج؟", "120"),
    ("en", "What is the minimum attendance percentage?", "75"),
]


def _wait(base_url: str, client: httpx.Client, timeout: float) -> dict:
    deadline = time.time() + timeout
    last_error = ""
    while time.time() < deadline:
        try:
            resp = client.get(base_url + "/health")
            if resp.status_code == 200:
                return resp.json()
            last_error = f"HTTP {resp.status_code}"
        except httpx.HTTPError as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(1.0)
    raise RuntimeError(f"App did not become healthy: {last_error}")


def _login(base_url: str, client: httpx.Client, email: str) -> dict:
    resp = client.post(base_url + "/auth/request-code", json={"email": email})
    resp.raise_for_status()
    code = resp.json().get("debug_code")
    if not code:
        raise RuntimeError("No debug_code returned. Start the app with OTP_DEV_ECHO=true for this test.")
    resp = client.post(base_url + "/auth/verify", json={"email": email, "code": code})
    resp.raise_for_status()
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _upload(base_url: str, client: httpx.Client, headers: dict, path: Path, title: str) -> dict:
    with path.open("rb") as fh:
        resp = client.post(
            base_url + "/documents",
            headers=headers,
            files={"file": (path.name, fh, "application/pdf")},
            data={"title": title, "doc_type": "regulation", "access_level": "public"},
        )
    if resp.status_code == 409:
        return {"duplicate": True, "detail": resp.json().get("detail")}
    resp.raise_for_status()
    return resp.json()["document"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8010")
    parser.add_argument("--no-server", action="store_true", help="Use an already-running server.")
    parser.add_argument("--timeout", type=float, default=600.0, help="First-request timeout (model load).")
    args = parser.parse_args()

    settings = get_settings()
    env = os.environ.copy()
    env["OTP_DEV_ECHO"] = "true"
    env["PYTHONIOENCODING"] = "utf-8"

    server = None
    if not args.no_server:
        port = args.base_url.rsplit(":", 1)[-1].split("/")[0]
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", port],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    summary: dict = {"base_url": args.base_url, "documents": [], "questions": []}
    try:
        with httpx.Client(timeout=httpx.Timeout(args.timeout, connect=10.0)) as client:
            health = _wait(args.base_url, client, 90)
            print("health:", json.dumps(health, ensure_ascii=False))
            headers = _login(args.base_url, client, settings.admin_email)
            print("login: ok")

            for path, title in zip(SAMPLES, ["University Regulations (Arabic)", "University Regulations (English)"]):
                doc = _upload(args.base_url, client, headers, path, title)
                print("upload:", path.name, "->", doc.get("title", doc))
                summary["documents"].append(doc)

            for lang, question, expected in QUESTIONS:
                resp = client.post(
                    args.base_url + "/chat/ask",
                    headers=headers,
                    json={"question": question, "top_k": 5},
                )
                resp.raise_for_status()
                data = resp.json()
                cited = [s for s in data["sources"] if s.get("cited")]
                print(f"\n[{lang}] Q: {question}")
                print("  A:", data["answer"])
                print("  llm:", data.get("llm"), "retrieved:", data.get("retrieved"),
                      "sources:", [(s["document_title"], s["page_number"], s["cited"]) for s in data["sources"]])
                summary["questions"].append(
                    {
                        "language": lang,
                        "question": question,
                        "expected_in_answer": expected,
                        "answer": data["answer"],
                        "sources": data["sources"],
                        "cited_sources": len(cited),
                        "llm": data.get("llm"),
                        "retrieved": data.get("retrieved"),
                        "not_enough_information": data.get("not_enough_information"),
                    }
                )

        out = ROOT / "evaluation" / "results"
        out.mkdir(parents=True, exist_ok=True)
        (out / "live_smoke.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved -> {out / 'live_smoke.json'}")
        return 0
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover
                server.kill()


if __name__ == "__main__":
    raise SystemExit(main())
