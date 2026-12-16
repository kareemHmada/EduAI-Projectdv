"""Formal-ish RAG evaluation (Step 10).

Evaluates the system on:
  - retrieval accuracy      (are the right pages retrieved? hit@k)
  - faithfulness to source  (is the answer supported by retrieved context?)
  - citation correctness    (are cited [n] valid + on the right document/page?)
  - access-control tests    (does a student ever see a quality-only document?)
  - admits-unknown          (does it say "not enough information" instead of inventing?)

Runs with the real local embedding model (BGE-M3) by default and the
key-free extractive LLM. Set `EVAL_LLM_PROVIDER=openai` for generated answers.
`EVAL_EMBEDDING_PROVIDER=hashing` is a fast, NON-SEMANTIC smoke run (no model
download) — expect poor retrieval; it only checks that the pipeline runs.
Replace the sample dataset with reference answers from domain specialists for a
formal evaluation.

Run:  python evaluation/evaluate.py
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.config import Settings  # noqa: E402
from backend.database.models import (  # noqa: E402
    AccessLevel,
    Base,
    Chunk,
    Document,
    DocumentStatus,
    Role,
    RoleName,
    University,
    User,
)
from backend.embeddings.factory import get_embedding_provider  # noqa: E402
from backend.rag.answer import answer_question  # noqa: E402
from backend.rag.llm import ExtractiveLLM, get_llm  # noqa: E402
from backend.rag.prompts import NOT_ENOUGH_INFO, NOT_ENOUGH_INFO_AR  # noqa: E402
from backend.rag.vector_store import InMemoryVectorStore, VectorRecord  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent


@dataclass
class EvalReport:
    total_questions: int = 0
    retrieval_questions: int = 0
    followup_questions: int = 0
    retrieval_hit_at_k: float = 0.0
    retrieval_mrr: float = 0.0
    citation_correctness: float = 0.0
    answer_reference_f1: float = 0.0
    admits_unknown_rate: float = 0.0
    unknown_total: int = 0
    faithfulness: float = 0.0
    embedding_provider: str = ""
    llm_provider: str = ""
    min_relevance: float = 0.0
    access_control_violations: int = 0
    details: list[dict] = field(default_factory=list)


def _index_corpus(db, store, corpus: list[dict]):
    info = db._eval  # type: ignore[attr-defined]
    for d in corpus:
        doc = Document(
            title=d["title"],
            sha256=d["id"].ljust(64, "0")[:64],
            original_filename=f"{d['id']}.pdf",
            stored_filename=f"{d['id']}.pdf",
            storage_path="",
            access_level=AccessLevel(d.get("access_level", "public")),
            status=DocumentStatus.INDEXED,
            university_id=info["university"].id,
            language=d.get("language", "en"),
        )
        db.add(doc)
        db.flush()
        for page in d["pages"]:
            chunk = Chunk(
                document_id=doc.id,
                page_number=page["page_number"],
                chunk_index=0,
                text=page["text"],
                char_count=len(page["text"]),
                language=d.get("language", "en"),
                chroma_id=f"eval-{doc.id}-{page['page_number']}",
                meta={},
            )
            db.add(chunk)
            db.flush()
            store.upsert(
                [VectorRecord(
                    id=chunk.chroma_id,
                    embedding=EMB.embed_documents([chunk.text])[0],
                    document=chunk.text,
                    metadata={
                        "document_id": doc.id, "chunk_id": chunk.id, "page_number": chunk.page_number,
                        "access_level": doc.access_level.value, "faculty_id": "", "department_id": "",
                        "university_id": info["university"].id, "language": chunk.language,
                        "status": "indexed", "doc_type": "other",
                    },
                )]
            )
    db.commit()


def _norm_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[^\W\d_]+", text.lower(), re.UNICODE) if len(t) > 2}


EMB = None  # set inside run_evaluation


def run_evaluation(corpus_path: Path, dataset_path: Path, top_k: int = 5) -> EvalReport:
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    dataset = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    roles = {n: Role(name=n) for n in RoleName}
    for r in roles.values():
        db.add(r)
    uni = University(name="Eval University", code="EVAL")
    db.add(uni)
    db.flush()
    db._eval = {"university": uni}  # type: ignore[attr-defined]
    db.commit()

    embedding_provider = os.environ.get("EVAL_EMBEDDING_PROVIDER", "bge-m3")
    llm_provider = os.environ.get("EVAL_LLM_PROVIDER", "extractive")
    # BGE-M3 needs the semantic cut-off; hashing fallback uses a looser one.
    default_relevance = "0.45" if embedding_provider.strip().lower() == "bge-m3" else "0.35"
    settings = Settings(
        secret_key="eval",
        embedding_provider=embedding_provider,
        vector_store="memory",
        llm_provider=llm_provider,
        top_k=top_k,
        min_relevance=float(os.environ.get("EVAL_MIN_RELEVANCE", default_relevance)),
    )
    global EMB
    EMB = get_embedding_provider(settings)
    llm = ExtractiveLLM() if llm_provider.strip().lower() == "extractive" else get_llm(settings)
    store = InMemoryVectorStore()
    _index_corpus(db, store, corpus)

    users = {
        "student": User(id=101, email="s@x", name="s", role=roles[RoleName.STUDENT], role_id=roles[RoleName.STUDENT].id, university_id=uni.id, is_active=True),
        "instructor": User(id=102, email="i@x", name="i", role=roles[RoleName.INSTRUCTOR], role_id=roles[RoleName.INSTRUCTOR].id, university_id=uni.id, is_active=True),
        "quality": User(id=103, email="q@x", name="q", role=roles[RoleName.QUALITY], role_id=roles[RoleName.QUALITY].id, university_id=uni.id, is_active=True),
        "admin": User(id=104, email="a@x", name="a", role=roles[RoleName.ADMIN], role_id=roles[RoleName.ADMIN].id, university_id=uni.id, is_active=True),
    }

    report = EvalReport(
        total_questions=len(dataset),
        embedding_provider=embedding_provider,
        llm_provider=llm_provider,
        min_relevance=settings.min_relevance,
    )
    hits = citations_ok = citations_total = faithful = faithful_total = admitted = 0
    reciprocal_rank = 0.0
    reference_f1 = 0.0
    reference_total = 0

    for item in dataset:
        user = users.get(item.get("role", "student"), users["student"])
        history_text = item.get("history", "")
        if item.get("follow_up", False):
            report.followup_questions += 1
        result = answer_question(
            db,
            user,
            item["question"],
            store=store,
            embeddings=EMB,
            settings=settings,
            llm=llm,
            history_text=history_text,
            top_k=top_k,
        )
        retrieved_docs_pages = {(s.document_title, s.page_number) for s in result.sources}

        # --- admits-unknown -------------------------------------------------
        if item.get("answerable", True) is False:
            report.unknown_total += 1
            if (
                result.not_enough_information
                and result.answer in (NOT_ENOUGH_INFO, NOT_ENOUGH_INFO_AR)
                and not result.llm_called
            ):
                admitted += 1
            report.details.append(
                {
                    "question": item["question"],
                    "follow_up": item.get("follow_up", False),
                    "answer": result.answer,
                    "unknown_admitted": result.not_enough_information,
                }
            )
            continue

        # --- retrieval evaluation (hit@k + MRR on document/page) ------------
        report.retrieval_questions += 1
        expected = (item.get("expected_document_title"), item.get("expected_page"))
        rank = next(
            (
                position
                for position, source in enumerate(result.sources, start=1)
                if source.document_title == expected[0]
                and (expected[1] is None or source.page_number == expected[1])
            ),
            None,
        )
        hit = rank is not None
        hits += int(hit)
        if rank is not None:
            reciprocal_rank += 1.0 / rank

        # --- citation correctness -------------------------------------------
        for source in result.sources:
            if source.cited:
                citations_total += 1
                if (source.document_title, source.page_number) in retrieved_docs_pages and source.snippet:
                    citations_ok += 1

        # --- answer evaluation: faithfulness + reference token F1 -----------
        ctx_tokens = set().union(*[_norm_tokens(source.snippet) for source in result.sources]) if result.sources else set()
        ans_tokens = _norm_tokens(re.sub(r"\[\d+\]", "", result.answer))
        header_tokens = _norm_tokens("based on available sources بناء على المصادر المتاحة page")
        content_tokens = ans_tokens - header_tokens - {source.document_title.lower() for source in result.sources}
        if content_tokens:
            faithful_total += 1
            support = len(content_tokens & ctx_tokens) / len(content_tokens)
            faithful += int(support >= 0.5)

        reference = item.get("reference_answer")
        if reference:
            reference_total += 1
            ref_tokens = _norm_tokens(reference)
            if ref_tokens and ans_tokens:
                overlap = len(ans_tokens & ref_tokens)
                precision = overlap / len(ans_tokens)
                recall = overlap / len(ref_tokens)
                reference_f1 += (
                    2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
                )

        # --- access-control --------------------------------------------------
        for source in result.sources:
            doc_title = source.document_title
            doc = next((d for d in db.query(Document).all() if d.title == doc_title), None)
            if doc is not None and doc.access_level == AccessLevel.QUALITY and user.role_name not in ("quality", "admin"):
                report.access_control_violations += 1
            if doc is not None and doc.access_level == AccessLevel.RESTRICTED and user.role_name != "admin":
                report.access_control_violations += 1

        report.details.append(
            {
                "question": item["question"],
                "follow_up": item.get("follow_up", False),
                "retrieval_hit": hit,
                "retrieval_rank": rank,
                "answer": result.answer,
                "sources": [(s.document_title, s.page_number, s.cited) for s in result.sources],
            }
        )

    answerable = max(1, sum(1 for i in dataset if i.get("answerable", True)))
    report.retrieval_hit_at_k = round(hits / answerable, 4)
    report.retrieval_mrr = round(reciprocal_rank / answerable, 4)
    report.citation_correctness = round(citations_ok / max(1, citations_total), 4)
    report.faithfulness = round(faithful / max(1, faithful_total), 4)
    report.answer_reference_f1 = round(reference_f1 / max(1, reference_total), 4)
    report.admits_unknown_rate = round(admitted / max(1, report.unknown_total), 4)
    return report


def main() -> None:
    corpus_path = EVAL_DIR / "sample_corpus.json"
    dataset_path = EVAL_DIR / "sample_dataset.jsonl"
    report = run_evaluation(corpus_path, dataset_path)
    summary = {
        "total_questions": report.total_questions,
        "embedding_provider": report.embedding_provider,
        "llm_provider": report.llm_provider,
        "min_relevance": report.min_relevance,
        "retrieval": {
            "questions": report.retrieval_questions,
            "hit@k": report.retrieval_hit_at_k,
            "mrr": report.retrieval_mrr,
        },
        "answer": {
            "faithfulness_to_source": report.faithfulness,
            "citation_correctness": report.citation_correctness,
            "answer_reference_f1": report.answer_reference_f1,
            "admits_unknown_rate": report.admits_unknown_rate,
        },
        "follow_up_questions": report.followup_questions,
        "unknown_questions": report.unknown_total,
        "access_control_violations": report.access_control_violations,
        # Backwards-compatible flat aliases.
        "retrieval_accuracy_hit@k": report.retrieval_hit_at_k,
        "faithfulness_to_source": report.faithfulness,
        "citation_correctness": report.citation_correctness,
        "admits_unknown_rate": report.admits_unknown_rate,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    out = EVAL_DIR / "results"
    out.mkdir(exist_ok=True)
    payload = json.dumps({"summary": summary, "details": report.details}, indent=2, ensure_ascii=False)
    (out / "report.json").write_text(payload, encoding="utf-8")
    tag = f"report_{report.embedding_provider}_{report.llm_provider}.json"
    (out / tag).write_text(payload, encoding="utf-8")
    print(f"\nFull report -> {out / 'report.json'} (also {tag})")


if __name__ == "__main__":
    main()
