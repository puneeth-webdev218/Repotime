"""Architecture overview, snapshots, milestones, and Architecture Decision Records (ADRs) endpoints."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.timeline import to_milestone_response, to_snapshot_response
from app.database import get_db
from app.models.architecture import (
    ArchitectureDecisionRecord,
    ArchitectureMilestone,
    ArchitectureSnapshot,
)
from app.models.user import User
from app.schemas.architecture import (
    ADRResponse,
    ADRUpdateRequest,
    ArchitectureMilestoneResponse,
    ArchitectureOverviewResponse,
    ArchitectureSnapshotResponse,
)
from app.services.auth_service import require_repository_access

router = APIRouter(prefix="/api/repositories/{repository_id}", tags=["Architecture"])


def _to_adr_response(adr: ArchitectureDecisionRecord) -> ADRResponse:
    return ADRResponse(
        id=adr.id,
        repository_id=adr.repository_id,
        milestone_id=adr.milestone_id,
        adr_number=adr.adr_number,
        adr_code=adr.adr_code,
        title=adr.title,
        decision_date=adr.decision_date,
        status=adr.status,
        context=adr.context,
        decision=adr.decision,
        alternatives=adr.alternatives_json or [],
        consequences=adr.consequences_json or [],
        supporting_commits=adr.supporting_commits_json or [],
        evidence_quality=adr.evidence_quality,
        confidence=adr.confidence,
        is_user_edited=adr.is_user_edited,
        updated_at=adr.updated_at,
    )


@router.get("/architecture", response_model=ArchitectureOverviewResponse)
def get_architecture_overview(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)
    milestones = list(
        db.scalars(
            select(ArchitectureMilestone)
            .where(ArchitectureMilestone.repository_id == repository_id)
            .order_by(ArchitectureMilestone.sequence_order)
        ).all()
    )
    snapshots = list(
        db.scalars(
            select(ArchitectureSnapshot)
            .where(ArchitectureSnapshot.repository_id == repository_id)
            .order_by(ArchitectureSnapshot.version_order)
        ).all()
    )
    latest = to_snapshot_response(snapshots[-1]) if snapshots else None
    return ArchitectureOverviewResponse(
        repository_id=repository_id,
        narrative=repo.architecture_narrative,
        milestones_count=len(milestones),
        snapshots_count=len(snapshots),
        latest_snapshot=latest,
    )


@router.get("/architecture/snapshots", response_model=List[ArchitectureSnapshotResponse])
def get_architecture_snapshots(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    snapshots = list(
        db.scalars(
            select(ArchitectureSnapshot)
            .where(ArchitectureSnapshot.repository_id == repository_id)
            .order_by(ArchitectureSnapshot.version_order)
        ).all()
    )
    return [to_snapshot_response(s) for s in snapshots]


@router.get("/milestones", response_model=List[ArchitectureMilestoneResponse])
def get_milestones(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    milestones = list(
        db.scalars(
            select(ArchitectureMilestone)
            .where(ArchitectureMilestone.repository_id == repository_id)
            .order_by(ArchitectureMilestone.sequence_order)
        ).all()
    )
    return [to_milestone_response(m) for m in milestones]


@router.get("/adrs", response_model=List[ADRResponse])
def get_adrs(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    adrs = list(
        db.scalars(
            select(ArchitectureDecisionRecord)
            .where(ArchitectureDecisionRecord.repository_id == repository_id)
            .order_by(ArchitectureDecisionRecord.adr_number)
        ).all()
    )
    return [_to_adr_response(a) for a in adrs]


@router.put("/adrs/{adr_id}", response_model=ADRResponse)
def update_adr(
    repository_id: str,
    adr_id: str,
    payload: ADRUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    adr = db.get(ArchitectureDecisionRecord, adr_id)
    if not adr or adr.repository_id != repository_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ADR not found.")

    if payload.title is not None:
        adr.title = payload.title.strip()
    if payload.status is not None:
        adr.status = payload.status
    if payload.context is not None:
        adr.context = payload.context
    if payload.decision is not None:
        adr.decision = payload.decision
    if payload.alternatives is not None:
        adr.alternatives_json = payload.alternatives
    if payload.consequences is not None:
        adr.consequences_json = payload.consequences
    adr.is_user_edited = True

    db.add(adr)
    db.commit()
    db.refresh(adr)
    return _to_adr_response(adr)


@router.get("/adrs/{adr_id}/export")
def export_adr_markdown(
    repository_id: str,
    adr_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    adr = db.get(ArchitectureDecisionRecord, adr_id)
    if not adr or adr.repository_id != repository_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ADR not found.")

    alts = "\n".join(f"- {a}" for a in (adr.alternatives_json or [])) or "- None recorded"
    cons = "\n".join(f"- {c}" for c in (adr.consequences_json or [])) or "- None recorded"
    commits = "\n".join(f"- `{c}`" for c in (adr.supporting_commits_json or [])) or "- None"

    md = (
        f"# {adr.adr_code}: {adr.title}\n\n"
        f"- **Date:** {adr.decision_date.date().isoformat()}\n"
        f"- **Status:** {adr.status}\n"
        f"- **Evidence Quality:** {adr.evidence_quality}\n"
        f"- **AI Confidence:** {adr.confidence}\n\n"
        f"## Context\n{adr.context}\n\n"
        f"## Decision\n{adr.decision}\n\n"
        f"## Alternatives Considered\n{alts}\n\n"
        f"## Consequences\n{cons}\n\n"
        f"## Supporting Commits\n{commits}\n"
    )
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{adr.adr_code.lower()}.md"'},
    )
