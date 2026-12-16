"""Language detection tests."""
from backend.document_processing.language import AR, EN, UNKNOWN, arabic_letter_ratio, detect_language

ARABIC_TEXT = "اللائحة الجامعية تنص على متطلبات التخرج والحد الأدنى من الساعات المعتمدة للطلاب."
ENGLISH_TEXT = "The university regulations specify graduation requirements and minimum credit hours."


def test_arabic_detected():
    assert detect_language(ARABIC_TEXT) == AR


def test_english_detected():
    assert detect_language(ENGLISH_TEXT) == EN


def test_arabic_threshold_40_percent():
    # exactly at/above 40% Arabic letters -> ar
    half = ARABIC_TEXT + " " + ENGLISH_TEXT
    ratio = arabic_letter_ratio(half)
    assert 0.2 < ratio < 0.8
    # mostly-English mixed text below 40% Arabic -> en
    mostly_en = ENGLISH_TEXT * 3 + " " + "مرحبا"
    assert arabic_letter_ratio(mostly_en) < 0.4
    assert detect_language(mostly_en) == EN


def test_empty_and_numbers_unknown():
    assert detect_language("") == UNKNOWN
    assert detect_language("12345 !!! ???") == UNKNOWN


def test_arabic_ratio():
    assert arabic_letter_ratio(ARABIC_TEXT) >= 0.4
    assert arabic_letter_ratio(ENGLISH_TEXT) == 0.0
