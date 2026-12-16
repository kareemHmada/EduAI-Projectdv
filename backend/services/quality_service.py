"""Quality tools (Step 9): standards/requirements/evidence CRUD, gaps, suggest-evidence."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.database.models import (
    Evidence,
    EvidenceStatus,
    QualityRequirement,
    QualityStandard,
    User,
    utcnow,
)
from backend.embeddings.base import EmbeddingProvider
from backend.rag.retrieval import retrieve
from backend.rag.vector_store import VectorStore

# --------------------------------------------------------------------------
# CRUD
# --------------------------------------------------------------------------
def create_standard(db: Session, **fields) -> QualityStandard:
    std = QualityStandard(**fields)
    db.add(std)
    db.commit()
    db.refresh(std)
    return std


def create_requirement(db: Session, standard_id: int, **fields) -> QualityRequirement:
    req = QualityRequirement(standard_id=standard_id, **fields)
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


def create_evidence(db: Session, requirement_id: int, **fields) -> Evidence:
    ev = Evidence(requirement_id=requirement_id, **fields)
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


# --------------------------------------------------------------------------
# Gaps
# --------------------------------------------------------------------------
def gap_analysis(db: Session) -> dict:
    """Requirements with no CONFIRMED evidence + a coverage summary."""
    requirements = list(db.scalars(select(QualityRequirement).order_by(QualityRequirement.id)))
    confirmed_counts = dict(
        db.execute(
            select(Evidence.requirement_id, func.count(Evidence.id))
            .where(Evidence.status == EvidenceStatus.CONFIRMED)
            .group_by(Evidence.requirement_id)
        ).all()
    )
    suggested_counts = dict(
        db.execute(
            select(Evidence.requirement_id, func.count(Evidence.id))
            .where(Evidence.status == EvidenceStatus.SUGGESTED)
            .group_by(Evidence.requirement_id)
        ).all()
    )

    gaps = []
    covered = 0
    for req in requirements:
        confirmed = confirmed_counts.get(req.id, 0)
        suggested = suggested_counts.get(req.id, 0)
        if confirmed > 0:
            covered += 1
        else:
            gaps.append(
                {
                    "requirement_id": req.id,
                    "standard_id": req.standard_id,
                    "code": req.code,
                    "text": req.text,
                    "confirmed_evidence": 0,
                    "suggested_evidence": suggested,
                }
            )

    total = len(requirements)
    return {
        "gaps": gaps,  # requirements with no confirmed evidence
        "coverage": {
            "total_requirements": total,
            "requirements_with_confirmed_evidence": covered,
            "requirements_without_confirmed_evidence": total - covered,
            "coverage_ratio": round(covered / total, 4) if total else 0.0,
        },
    }


# --------------------------------------------------------------------------
# suggest-evidence: RAG over the requirement description; human approves.
# --------------------------------------------------------------------------
def suggest_evidence(
    db: Session,
    user: User,
    requirement_id: int,
    *,
    store: VectorStore,
    embeddings: EmbeddingProvider,
    settings: Settings | None = None,
    top_k: int | None = None,
    persist: bool = True,
) -> dict:
    """Find document pages that might support a requirement. Only SUGGESTS —
    evidence rows are created with status=suggested; a human must confirm."""
    settings = settings or get_settings()
    req = db.get(QualityRequirement, requirement_id)
    if req is None:
        raise ValueError(f"QualityRequirement {requirement_id} not found")

    query = req.text if not req.code else f"{req.code} {req.text}"
    hits = retrieve(
        db, user, query, store=store, embeddings=embeddings, settings=settings, top_k=top_k or settings.top_k
    )

    suggestions = [
        {
            "document_id": h.document_id,
            "document_title": h.document_title,
            "page_number": h.page_number,
            "snippet": _snippet(h.text),
            "score": h.score,
            "chunk_id": h.chunk_id,
        }
        for h in hits
    ]

    created_ids: list[int] = []
    if persist:
        for h in hits:
            ev = Evidence(
                requirement_id=req.id,
                document_id=h.document_id,
                chunk_id=h.chunk_id,
                page_number=h.page_number,
                snippet=_snippet(h.text),
                status=EvidenceStatus.SUGGESTED,  # NOT confirmed; human approval required
                score=h.score,
                created_by=user.id,
                created_at=utcnow(),
            )
            db.add(ev)
            db.flush()
            created_ids.append(ev.id)
        db.commit()

    return {"requirement_id": req.id, "suggestions": suggestions, "created_evidence_ids": created_ids, "human_approval_required": True}


def set_evidence_status(db: Session, evidence_id: int, status: EvidenceStatus, reviewed_by: int | None) -> Evidence:
    ev = db.get(Evidence, evidence_id)
    if ev is None:
        raise ValueError(f"Evidence {evidence_id} not found")
    ev.status = status
    ev.reviewed_by = reviewed_by
    db.commit()
    db.refresh(ev)
    return ev


def _snippet(text: str, max_len: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= max_len else text[:max_len].rsplit(" ", 1)[0] + "…"
