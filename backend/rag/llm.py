"""LLM client. Any OpenAI-compatible API (Groq + Llama 3.3 70B by default),
low temperature (0.1) for factual answers. Plus an offline `extractive` provider.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Protocol

import httpx

from backend.config import Settings, get_settings
from backend.rag.prompts import NOT_ENOUGH_INFO, format_source


class LLM(Protocol):
    name: str

    def complete(self, messages: list[dict], **kwargs) -> str: ...

    def complete_stream(self, messages: list[dict], **kwargs) -> Iterator[str]: ...


class LLMNotConfiguredError(RuntimeError):
    pass


class OpenAICompatibleLLM:
    """POST {base_url}/chat/completions with a bearer key."""

    name = "openai-compatible"

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def complete(self, messages: list[dict], **kwargs) -> str:
        s = self.settings
        if not s.llm_api_key:
            raise LLMNotConfiguredError(
                "LLM_API_KEY is not set. Set it (e.g. a Groq key) or use LLM_PROVIDER=extractive."
            )
        payload = {
            "model": kwargs.get("model", s.llm_model),
            "messages": messages,
            "temperature": kwargs.get("temperature", s.llm_temperature),
            "max_tokens": kwargs.get("max_tokens", s.llm_max_tokens),
        }
        url = s.llm_base_url.rstrip("/") + "/chat/completions"
        try:
            with httpx.Client(timeout=s.llm_timeout_seconds) as client:
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {s.llm_api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise RuntimeError(f"LLM request failed: {exc}") from exc
        try:
            return data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected LLM response shape: {data!r}") from exc

    def complete_stream(self, messages: list[dict], **kwargs) -> Iterator[str]:
        """Yield answer text deltas from an OpenAI-compatible SSE stream."""
        s = self.settings
        if not s.llm_api_key:
            raise LLMNotConfiguredError(
                "LLM_API_KEY is not set. Set it (e.g. a Groq key) or use LLM_PROVIDER=extractive."
            )
        payload = {
            "model": kwargs.get("model", s.llm_model),
            "messages": messages,
            "temperature": kwargs.get("temperature", s.llm_temperature),
            "max_tokens": kwargs.get("max_tokens", s.llm_max_tokens),
            "stream": True,
        }
        url = s.llm_base_url.rstrip("/") + "/chat/completions"
        try:
            with httpx.Client(timeout=s.llm_timeout_seconds) as client:
                with client.stream(
                    "POST",
                    url,
                    headers={"Authorization": f"Bearer {s.llm_api_key}", "Content-Type": "application/json"},
                    json=payload,
                ) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        if not line:
                            continue
                        if line.startswith(":"):
                            continue  # SSE comment / heartbeat
                        data = line[5:].strip() if line.startswith("data:") else line.strip()
                        if not data or data == "[DONE]":
                            if data == "[DONE]":
                                break
                            continue
                        try:
                            event = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        choices = event.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield content
        except httpx.HTTPError as exc:
            raise RuntimeError(f"LLM streaming request failed: {exc}") from exc


class ExtractiveLLM:
    """Offline provider: builds a cited answer purely from retrieved context.

    NOT a generative LLM. It quotes the numbered sources verbatim with [n]
    citations so the pipeline works with no LLM key. Clearly reports
    `name='extractive'`. Used only when LLM_PROVIDER=extractive.
    """

    name = "extractive"

    def complete(self, messages: list[dict], **kwargs) -> str:
        # Last user message contains <context>…</context> + question.
        user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        context = _extract_tag(user_msg, "context")
        question = user_msg.split("Question:", 1)[-1].strip()
        sources = _parse_sources(context)
        if not sources:
            return NOT_ENOUGH_INFO
        arabic = _is_arabic(question)
        header = "بناءً على المصادر المتاحة:" if arabic else "Based on the available sources:"
        lines = [header]
        for idx, snippet in sources[:5]:
            lines.append(f"[{idx}] {snippet}")
        return "\n\n".join(lines)

    def complete_stream(self, messages: list[dict], **kwargs) -> Iterator[str]:
        """Simulate streaming for the offline provider."""
        text = self.complete(messages, **kwargs)
        step = 48
        for i in range(0, len(text), step):
            yield text[i : i + step]


def _extract_tag(text: str, tag: str) -> str:
    start = text.find(f"<{tag}>")
    end = text.find(f"</{tag}>")
    if start == -1 or end == -1:
        return ""
    return text[start + len(tag) + 2 : end].strip()


def _parse_sources(context: str) -> list[tuple[int, str]]:
    import re

    out = []
    for m in re.finditer(r"\[(\d+)\]\s*\(([^\n]*?)\)\s*(.*?)(?=\n\n\[\d+\]|\Z)", context, re.S):
        idx = int(m.group(1))
        title_page = m.group(2).strip()
        body = " ".join(m.group(3).split())
        snippet = body[:400].rsplit(" ", 1)[0] if len(body) > 400 else body
        out.append((idx, f"{snippet} ({title_page})" if title_page else snippet))
    return out


def _is_arabic(text: str) -> bool:
    arabic = sum(1 for ch in text if "\u0600" <= ch <= "\u06ff")
    letters = sum(1 for ch in text if ch.isalpha())
    return letters > 0 and arabic / letters >= 0.4


def get_llm(settings: Settings | None = None) -> LLM:
    settings = settings or get_settings()
    provider = settings.llm_provider.lower()
    if provider in ("extractive", "none", "offline", "noop"):
        return ExtractiveLLM()
    if provider in ("openai", "openai-compatible", "groq"):
        return OpenAICompatibleLLM(settings)
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")
