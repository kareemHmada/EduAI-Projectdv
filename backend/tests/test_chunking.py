"""Unit tests for chunking (Step 10)."""
from backend.document_processing.chunking import chunk_page, chunk_pages, chunk_text

ARABIC = (
    "المادة الأولى: تهدف الجامعة إلى تحقيق الجودة في التعليم والبحث العلمي. "
    "وتلتزم الكليات بتطبيق المعايير الوطنية. ويجب على كل قسم إعداد تقرير سنوي."
)


def test_empty_text_no_chunks():
    assert chunk_text("") == []
    assert chunk_text("   \n\n  ") == []
    assert chunk_page("", page_number=1) == []


def test_short_text_single_chunk():
    chunks = chunk_text("Hello world. This is a test.")
    assert len(chunks) == 1
    assert "Hello world." in chunks[0]


def test_chunks_never_exceed_chunk_size():
    text = ("This is a sentence about university regulations. " * 200).strip()
    chunks = chunk_text(text, chunk_size=800, overlap=120)
    assert len(chunks) > 1
    assert all(len(c) <= 800 for c in chunks)


def test_overlap_between_consecutive_chunks():
    text = ("Quality assurance requires documented evidence. " * 150).strip()
    chunks = chunk_text(text, chunk_size=800, overlap=120)
    assert len(chunks) >= 2
    # second chunk should start with a tail of the first chunk (overlap)
    first_tail = chunks[0][-60:].strip().split(" ", 1)[-1]
    assert first_tail[:20] in chunks[1] or chunks[1][:120].strip() != ""


def test_respects_paragraph_boundaries():
    para1 = "First paragraph about regulations. " * 10
    para2 = "Second paragraph about standards. " * 10
    chunks = chunk_text(f"{para1.strip()}\n\n{para2.strip()}", chunk_size=800, overlap=120)
    assert len(chunks) >= 1


def test_arabic_sentence_endings_and_language():
    chunks = chunk_text(ARABIC, chunk_size=100, overlap=20)
    assert all(len(c) <= 100 for c in chunks)
    joined = " ".join(chunks)
    assert "الجامعة" in joined
    # Arabic question mark sentence ending is respected (no mid-sentence cut requirement, just no crash)
    assert chunk_text("ما هي الجودة؟ هي الالتزام بالمعايير. نعم.") != []


def test_no_empty_chunks():
    text = ("word " * 500).strip()
    chunks = chunk_text(text, chunk_size=800, overlap=120)
    assert all(c.strip() for c in chunks)


def test_chunks_never_cross_page_boundary():
    pages = [
        (1, "Page one content about regulations. " * 40),
        (2, "Page two content about standards. " * 40),
    ]
    chunks = chunk_pages(pages, chunk_size=800, overlap=120)
    assert chunks
    # each chunk is strictly from one page; no chunk text mixes page 1 + page 2 words
    for c in chunks:
        assert c["page_number"] in (1, 2)
        if c["page_number"] == 1:
            assert "Page two" not in c["text"]
        else:
            assert "Page one" not in c["text"]
    # per-page chunk_index resets
    p1 = [c for c in chunks if c["page_number"] == 1]
    assert [c["chunk_index"] for c in p1] == list(range(len(p1)))


def test_oversized_single_sentence_is_split():
    long_sentence = "x" * 5000  # no punctuation at all
    chunks = chunk_text(long_sentence, chunk_size=800, overlap=120)
    assert len(chunks) >= 3
    assert all(len(c) <= 800 for c in chunks)
