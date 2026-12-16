"""Language detection. Arabic if >= 40% of letters are Arabic."""
from __future__ import annotations

import re

ARABIC_LETTER = re.compile(
    "["
    "\u0600-\u06ff"  # Arabic
    "\u0750-\u077f"  # Arabic Supplement
    "\u08a0-\u08ff"  # Arabic Extended-A
    "\ufb50-\ufdff"  # Arabic Presentation Forms-A
    "\ufe70-\ufeff"  # Arabic Presentation Forms-B
    "]"
)
LATIN_LETTER = re.compile(r"[A-Za-z]")
ANY_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)  # unicode letters

ARABIC_THRESHOLD = 0.40

AR = "ar"
EN = "en"
UNKNOWN = "unknown"


def arabic_letter_ratio(text: str) -> float:
    letters = ANY_LETTER.findall(text)
    if not letters:
        return 0.0
    arabic = sum(1 for ch in letters if ARABIC_LETTER.match(ch))
    return arabic / len(letters)


def detect_language(text: str) -> str:
    """Return 'ar' if Arabic letters >= 40% of all letters, 'en' if mostly Latin, else 'unknown'."""
    letters = ANY_LETTER.findall(text)
    if not letters:
        return UNKNOWN
    if arabic_letter_ratio(text) >= ARABIC_THRESHOLD:
        return AR
    latin = sum(1 for ch in letters if LATIN_LETTER.match(ch))
    return EN if latin / len(letters) >= 0.5 else UNKNOWN
