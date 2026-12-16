"""Probe configured AI providers and report reachability/model availability.

Secrets are read from the environment / `.env` and are NEVER printed.
Run:  python -m scripts.check_providers
"""
from __future__ import annotations

import os

import httpx

from backend.config import _load_dotenv

_load_dotenv()

TIMEOUT = httpx.Timeout(25.0, connect=10.0)

PROVIDERS = [
    ("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY"),
    ("nvidia_2", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY_2"),
    ("sambanova", "https://api.sambanova.ai/v1", "SAMBANOVA_API_KEY"),
]


def _mask(value: str) -> str:
    if not value:
        return "(missing)"
    return f"{value[:4]}…{value[-2:]} (len={len(value)})"


def probe_openai_compatible(name: str, base_url: str, env_name: str) -> None:
    key = os.environ.get(env_name, "")
    print(f"\n[{name}] {base_url}")
    print(f"  key: {_mask(key)}")
    if not key:
        print("  result: SKIPPED (no key)")
        return
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            r = client.get(
                base_url.rstrip("/") + "/models",
                headers={"Authorization": f"Bearer {key}"},
            )
        print(f"  GET /models -> HTTP {r.status_code}")
        if r.status_code == 200:
            data = r.json()
            ids = [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]
            print(f"  models: {len(ids)}")
            interesting = [
                i for i in ids
                if any(k in i.lower() for k in ("kimi", "llama", "qwen", "deepseek", "glm", "gemma", "gpt-oss"))
            ]
            for model_id in interesting[:25]:
                print(f"    - {model_id}")
        else:
            print(f"  body: {r.text[:300]}")
    except httpx.HTTPError as exc:
        print(f"  result: NETWORK ERROR {type(exc).__name__}: {exc}")


def probe_gemini() -> None:
    key = os.environ.get("GEMINI_API_KEY_LLM") or os.environ.get("GEMINI_API_KEY", "")
    print("\n[gemini] https://generativelanguage.googleapis.com/v1beta")
    print(f"  key: {_mask(key)}")
    if not key:
        print("  result: SKIPPED (no key)")
        return
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            r = client.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": key},
            )
        print(f"  GET /models -> HTTP {r.status_code}")
        if r.status_code == 200:
            names = [m.get("name", "") for m in r.json().get("models", [])]
            print(f"  models: {len(names)}")
            for n in names[:20]:
                print(f"    - {n}")
        else:
            print(f"  body: {r.text[:300]}")
    except httpx.HTTPError as exc:
        print(f"  result: NETWORK ERROR {type(exc).__name__}: {exc}")


def probe_jina() -> None:
    key = os.environ.get("JINA_API_KEY", "")
    print("\n[jina] https://api.jina.ai/v1/embeddings")
    print(f"  key: {_mask(key)}")
    if not key:
        print("  result: SKIPPED (no key)")
        return
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            r = client.post(
                "https://api.jina.ai/v1/embeddings",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": "jina-embeddings-v3",
                    "task": "text-matching",
                    "dimensions": 1024,
                    "input": ["اختبار", "hello world"],
                },
            )
        print(f"  POST /embeddings -> HTTP {r.status_code}")
        if r.status_code == 200:
            data = r.json()
            vectors = data.get("data", [])
            dims = [len(v.get("embedding", [])) for v in vectors]
            print(f"  vectors: {len(vectors)} dims={dims} model={data.get('model')}")
        else:
            print(f"  body: {r.text[:300]}")
    except httpx.HTTPError as exc:
        print(f"  result: NETWORK ERROR {type(exc).__name__}: {exc}")


def main() -> None:
    print("Provider reachability check (secrets masked)")
    for name, base, env in PROVIDERS:
        probe_openai_compatible(name, base, env)
    probe_gemini()
    probe_jina()


if __name__ == "__main__":
    main()
