"""Text cleaning: extra whitespace + invisible characters."""
from __future__ import annotations

import re
import unicodedata

# Invisible / zero-width / control characters (keep \n \t). BOM included.
_INVISIBLE = re.compile(
    "["
    "\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f"  # control chars
    "\u00ad"  # soft hyphen
    "\u200b-\u200f"  # zero-width space/joiner, LRM/RLM
    "\u202a-\u202e"  # bidi controls
    "\u2060-\u2064"  # word joiner, invisible operators
    "\ufeff"  # BOM / zero-width no-break space
    "\ufff9-\ufffb"  # interlinear annotation
    "]"
)
_MULTI_SPACE = re.compile(r"[ \t\u00a0\u2007\u202f]+")
_MULTI_NL = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    """Normalize Unicode, drop invisible characters, collapse whitespace."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _INVISIBLE.sub("", text)
    # Keep line structure but tidy spaces.
    lines = [_MULTI_SPACE.sub(" ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = _MULTI_NL.sub("\n\n", text)
    return text.strip()
