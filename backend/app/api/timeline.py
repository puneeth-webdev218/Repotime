"""Interactive timeline endpoint combining chronological commits, milestones, and snapshots."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.commits import to_commit_list_item
from app.api.deps import get_current_user
from app.database import get_db
from app.models.architecture import ArchitectureMilestone, ArchitectureSnapshot
from app.models.commit import Commit
from app.models.user import User
from app.schemas.analytics import TimelineResponse
from app.schemas.architecture import (
    ArchitectureComponentResponse,
    ArchitectureMilestoneResponse,
    ArchitectureRelationshipResponse,
    ArchitectureSnapshotResponse,
)
from app.services.auth_service import require_repository_access

router = APIRouter(prefix="/api/repositories/{repository_id}/timeline", tags=["Timeline"])


def to_milestone_response(m: ArchitectureMilestone) -> ArchitectureMilestoneResponse:
    return ArchitectureMilestoneResponse(
        id=m.id,
        commit_hash=m.commit_hash,
        milestone_date=m.milestone_date,
        sequence_order=m.sequence_order,
        title=m.title,
        milestone_type=m.milestone_type,
        description=m.description,
        previous_architecture=m.previous_architecture,
        new_architecture=m.new_architecture,
        evidence=m.evidence_json or [],
        benefits=m.benefits_json or [],
        tradeoffs=m.tradeoffs_json or [],
        confidence=m.confidence,
        analysis_source=m.analysis_source,
    )


def to_snapshot_response(s: ArchitectureSnapshot) -> ArchitectureSnapshotResponse:
    return ArchitectureSnapshotResponse(
        id=s.id,
        version_label=s.version_label,
        version_order=s.version_order,
        commit_hash=s.commit_hash,
        snapshot_date=s.snapshot_date,
        summary=s.summary,
        components=[
            ArchitectureComponentResponse(
                id=comp.id,
                component_key=comp.component_key,
                name=comp.name,
                component_type=comp.component_type,
                description=comp.description,
                technologies=comp.technologies_json or [],
                evidence_files=comp.evidence_files_json or [],
                change_status=comp.change_status,
                position_x=comp.position_x,
                position_y=comp.position_y,
            )
            for comp in s.components
        ],
        relationships=[
            ArchitectureRelationshipResponse(
                id=rel.id,
                source_key=rel.source_key,
                target_key=rel.target_key,
                protocol_or_label=rel.protocol_or_label,
                description=rel.description,
                evidence=rel.evidence_json or [],
            )
            for rel in s.relationships
        ],
    )


@router.get("", response_model=TimelineResponse)
def get_timeline(
    repository_id: str,
    category: Optional[str] = None,
    author: Optional[str] = None,
    branch: Optional[str] = None,
    architectural_only: bool = False,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    limit: int = Query(default=300, ge=1, le=1000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)

    all_commits = list(
        db.scalars(
            select(Commit)
            .where(Commit.repository_id == repository_id)
            .order_by(Commit.sequence_index)
        ).all()
    )

    authors = sorted({c.author_name for c in all_commits})
    categories = sorted({c.category for c in all_commits})
    branches = repo.branches_json or sorted({b for c in all_commits for b in (c.branches_json or [])})

    filtered = all_commits
    if category:
        filtered = [c for c in filtered if c.category == category]
    if author:
        filtered = [c for c in filtered if author.lower() in c.author_name.lower()]
    if branch:
        filtered = [c for c in filtered if branch in (c.branches_json or [])]
    if architectural_only:
        filtered = [c for c in filtered if c.is_architecturally_significant]
    if date_from:
        filtered = [c for c in filtered if c.committed_at >= date_from]
    if date_to:
        filtered = [c for c in filtered if c.committed_at <= date_to]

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

    return TimelineResponse(
        repository_id=repository_id,
        commits=[to_commit_list_item(c) for c in filtered[:limit]],
        milestones=[to_milestone_response(m) for m in milestones],
        snapshots=[to_snapshot_response(s) for s in snapshots],
        authors=authors,
        branches=branches,
        categories=categories,
    )
