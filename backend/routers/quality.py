"""Quality routes (Step 9). Quality + admin only. prefix /quality."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import require_quality
from backend.config import get_settings
from backend.database.models import Evidence, QualityRequirement, QualityStandard, User
from backend.database.session import get_db
from backend.schemas.quality import (
    EvidenceCreate,
    EvidenceUpdate,
    RequirementCreate,
    RequirementUpdate,
    StandardCreate,
    StandardUpdate,
    SuggestEvidenceRequest,
)
from backend.services import quality_service

router = APIRouter(prefix="/quality", tags=["quality"])


def _apply(obj, fields: dict):
    for key, value in fields.items():
        if value is not None or key in fields:
            setattr(obj, key, value)
    return obj


# ----------------------------- standards ----------------------------------
@router.post("/standards", status_code=status.HTTP_201_CREATED)
def create_standard(payload: StandardCreate, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    std = quality_service.create_standard(db, **payload.model_dump())
    return _standard_out(std)


@router.get("/standards")
def list_standards(db: Session = Depends(get_db), user: User = Depends(require_quality)):
    return [_standard_out(s) for s in db.scalars(select(QualityStandard).order_by(QualityStandard.id))]


@router.get("/standards/{standard_id}")
def get_standard(standard_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    return _standard_out(_standard_or_404(db, standard_id))


@router.patch("/standards/{standard_id}")
def update_standard(standard_id: int, payload: StandardUpdate, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    std = _standard_or_404(db, standard_id)
    _apply(std, payload.model_dump(exclude_unset=True))
    db.commit()
    db.refresh(std)
    return _standard_out(std)


@router.delete("/standards/{standard_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_standard(standard_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    db.delete(_standard_or_404(db, standard_id))
    db.commit()
    return None


# ---------------------------- requirements --------------------------------
@router.post("/standards/{standard_id}/requirements", status_code=status.HTTP_201_CREATED)
def create_requirement(standard_id: int, payload: RequirementCreate, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _standard_or_404(db, standard_id)
    req = quality_service.create_requirement(db, standard_id, **payload.model_dump())
    return _requirement_out(req)


@router.get("/standards/{standard_id}/requirements")
def list_requirements(standard_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _standard_or_404(db, standard_id)
    rows = db.scalars(select(QualityRequirement).where(QualityRequirement.standard_id == standard_id).order_by(QualityRequirement.order_index, QualityRequirement.id))
    return [_requirement_out(r) for r in rows]


@router.patch("/requirements/{requirement_id}")
def update_requirement(requirement_id: int, payload: RequirementUpdate, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    req = _requirement_or_404(db, requirement_id)
    _apply(req, payload.model_dump(exclude_unset=True))
    db.commit()
    db.refresh(req)
    return _requirement_out(req)


@router.delete("/requirements/{requirement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement(requirement_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    db.delete(_requirement_or_404(db, requirement_id))
    db.commit()
    return None


# ------------------------------- evidence ---------------------------------
@router.post("/requirements/{requirement_id}/evidence", status_code=status.HTTP_201_CREATED)
def create_evidence(requirement_id: int, payload: EvidenceCreate, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _requirement_or_404(db, requirement_id)
    ev = quality_service.create_evidence(db, requirement_id, created_by=user.id, **payload.model_dump())
    return _evidence_out(ev)


@router.get("/requirements/{requirement_id}/evidence")
def list_evidence(requirement_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    _requirement_or_404(db, requirement_id)
    rows = db.scalars(select(Evidence).where(Evidence.requirement_id == requirement_id).order_by(Evidence.id))
    return [_evidence_out(e) for e in rows]


@router.patch("/evidence/{evidence_id}")
def update_evidence(evidence_id: int, payload: EvidenceUpdate, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    ev = db.get(Evidence, evidence_id)
    if ev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evidence not found")
    _apply(ev, payload.model_dump(exclude_unset=True))
    if payload.status is not None:
        ev.reviewed_by = user.id  # human approval/rejection is recorded
    db.commit()
    db.refresh(ev)
    return _evidence_out(ev)


@router.delete("/evidence/{evidence_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_evidence(evidence_id: int, db: Session = Depends(get_db), user: User = Depends(require_quality)):
    ev = db.get(Evidence, evidence_id)
    if ev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evidence not found")
    db.delete(ev)
    db.commit()
    return None


# ------------------------------- gaps -------------------------------------
@router.get("/gaps")
def gaps(db: Session = Depends(get_db), user: User = Depends(require_quality)):
    """Requirements with no confirmed evidence + coverage summary."""
    return quality_service.gap_analysis(db)


# --------------------------- suggest-evidence -----------------------------
@router.post("/requirements/{requirement_id}/suggest-evidence")
def suggest_evidence(
    requirement_id: int,
    payload: SuggestEvidenceRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_quality),
):
    """RAG over the requirement description; suggests pages. Only suggests — a human approves."""
    _requirement_or_404(db, requirement_id)
    try:
        return quality_service.suggest_evidence(
            db,
            user,
            requirement_id,
            store=request.app.state.vector_store,
            embeddings=request.app.state.embeddings,
            settings=request.app.state.settings,
            top_k=payload.top_k,
            persist=payload.persist,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


# ------------------------------- helpers ----------------------------------
def _standard_or_404(db: Session, standard_id: int) -> QualityStandard:
    obj = db.get(QualityStandard, standard_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "QualityStandard not found")
    return obj


def _requirement_or_404(db: Session, requirement_id: int) -> QualityRequirement:
    obj = db.get(QualityRequirement, requirement_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "QualityRequirement not found")
    return obj


def _standard_out(s: QualityStandard) -> dict:
    return {
        "id": s.id, "code": s.code, "title": s.title, "description": s.description,
        "version": s.version, "issuer": s.issuer, "year": s.year,
        "requirements": [_requirement_out(r) for r in s.requirements],
    }


def _requirement_out(r: QualityRequirement) -> dict:
    return {"id": r.id, "standard_id": r.standard_id, "code": r.code, "text": r.text, "category": r.category, "order_index": r.order_index}


def _evidence_out(e: Evidence) -> dict:
    return {
        "id": e.id, "requirement_id": e.requirement_id, "document_id": e.document_id, "chunk_id": e.chunk_id,
        "page_number": e.page_number, "snippet": e.snippet, "note": e.note,
        "status": e.status.value if hasattr(e.status, "value") else e.status,
        "score": e.score, "created_by": e.created_by, "reviewed_by": e.reviewed_by,
    }
