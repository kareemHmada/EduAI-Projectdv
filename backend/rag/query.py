"""Query preparation for retrieval.

A follow-up such as "وضح الهدف الثاني" or "give an example" is not a complete
search query. When the latest question looks like a follow-up, a small amount
of the recent conversation is appended to the retrieval query only. The answer
prompt still receives the original question plus the full recent history.

This is deliberately a deterministic, offline step. It can later be replaced
by an LLM query-rewriter without changing the retrieval interface.
"""
from __future__ import annotations

import re

# Short questions and explicit references to the previous turn are treated as
# follow-ups. Matching is intentionally conservative: a normal standalone
# question should not drag old context into the embedding.
_FOLLOWUP_MARKERS = re.compile(
    r"("
    r"^\s*(and|or|also|then|so)\b|"
    r"\b(that|this|those|these|it|they|them|he|she|him|her|his|its|their|"
    r"the second|the third|the first|"
    r"explain more|more details?|give (?:me )?an example|elaborate|why|how about|what about)\b|"
    r"(?:^|\s)(?:هذا|هذه|ذلك|تلك|هؤلاء|هو|هي|هم|وضح|اشرح|اشرحلي|مثال|أمثلة|"
    r"الثاني|الثالث|الأول|السابق|السابقة|نفسه|نفسها|المزيد|زيد|لماذا|وكيف)(?:\s|$|؟|\?)"
    r")",
    re.IGNORECASE,
)

_SHORT_FOLLOWUP_WORDS = {
    "more", "why", "how", "example", "explain", "details", "continue",
    "المزيد", "لماذا", "كيف", "مثال", "اشرح", "وضح", "تابع", "زد",
}


def is_followup(question: str) -> bool:
    text = " ".join(question.split())
    if not text:
        return False
    words = re.findall(r"[^\W\d_]+", text, re.UNICODE)
    if len(words) <= 4 and any(w.lower() in _SHORT_FOLLOWUP_WORDS for w in words):
        return True
    return bool(_FOLLOWUP_MARKERS.search(text))


def _last_turns(history_text: str) -> list[str]:
    """Return the most recent user/assistant lines, oldest first."""
    lines = [line.strip() for line in history_text.splitlines() if line.strip()]
    useful = [line for line in lines if line.lower().startswith(("user:", "assistant:", "المستخدم:", "المساعد:"))]
    return useful[-3:]


def prepare_retrieval_query(question: str, history_text: str = "", *, max_chars: int = 1200) -> str:
    """Return the text to embed/search.

    Standalone questions are returned unchanged. For follow-ups, the previous
    two or three turns are appended (truncated) so the vector and keyword
    searches can resolve the reference.
    """
    question = " ".join(question.split())
    if not question or not history_text or not is_followup(question):
        return question

    context = " ".join(_last_turns(history_text))
    if not context:
        return question
    context = context[-max_chars:].strip()
    return f"{question}\n{context}".strip()
