"""Commit listing, pagination, filtering, detail, and diff endpoints."""

import math
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.commit import Commit
from app.models.user import User
from app.schemas.commit import (
    ChangedFileResponse,
    CommitAnalysisResponse,
    CommitDetailResponse,
    CommitDiffResponse,
    CommitListItemResponse,
    PaginatedCommitsResponse,
)
from app.services.auth_service import require_repository_access

router = APIRouter(prefix="/api/repositories/{repository_id}/commits", tags=["Commits"])


def to_commit_list_item(c: Commit) -> CommitListItemResponse:
    return CommitListItemResponse(
        id=c.id,
        commit_hash=c.commit_hash,
        short_hash=c.short_hash,
        parent_hashes=c.parent_hashes_json or [],
        is_merge=c.is_merge,
        author_name=c.author_name,
        author_email=c.author_email,
        committed_at=c.committed_at,
        sequence_index=c.sequence_index,
        subject=c.subject,
        message=c.message,
        branches=c.branches_json or [],
        tags=c.tags_json or [],
        pr_metadata=c.pr_metadata_json,
        files_changed_count=c.files_changed_count,
        insertions=c.insertions,
        deletions=c.deletions,
        category=c.category,
        is_architecturally_significant=c.is_architecturally_significant,
        dependency_changes=c.dependency_changes_json or [],
        structural_signals=c.structural_signals_json or [],
        summary=c.analysis.summary if c.analysis else None,
        confidence=c.analysis.confidence if c.analysis else None,
    )


def _find_commit(db: Session, repository_id: str, commit_hash: str) -> Commit:
    commit = db.scalar(
        select(Commit).where(
            Commit.repository_id == repository_id,
            (Commit.commit_hash == commit_hash) | (Commit.short_hash == commit_hash),
        )
    )
    if not commit:
        commit = db.scalar(
            select(Commit).where(
                Commit.repository_id == repository_id,
                Commit.commit_hash.startswith(commit_hash),
            )
        )
    if not commit:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Commit not found.")
    return commit


@router.get("", response_model=PaginatedCommitsResponse)
def list_commits(
    repository_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    category: Optional[str] = None,
    author: Optional[str] = None,
    branch: Optional[str] = None,
    search: Optional[str] = None,
    architectural_only: bool = False,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    order: str = Query(default="desc", pattern=r"^(asc|desc)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)

    stmt = select(Commit).where(Commit.repository_id == repository_id)
    if category:
        stmt = stmt.where(Commit.category == category)
    if architectural_only:
        stmt = stmt.where(Commit.is_architecturally_significant.is_(True))
    if date_from:
        stmt = stmt.where(Commit.committed_at >= date_from)
    if date_to:
        stmt = stmt.where(Commit.committed_at <= date_to)

    if order == "desc":
        stmt = stmt.order_by(desc(Commit.sequence_index))
    else:
        stmt = stmt.order_by(Commit.sequence_index)

    commits = list(db.scalars(stmt).all())

    if author:
        a_lower = author.lower()
        commits = [c for c in commits if a_lower in c.author_name.lower() or a_lower in c.author_email.lower()]
    if branch:
        commits = [c for c in commits if branch in (c.branches_json or [])]
    if search:
        q = search.lower()
        commits = [
            c for c in commits
            if q in c.message.lower()
            or q in c.commit_hash.lower()
            or any(q in cf.file_path.lower() for cf in c.changed_files)
        ]

    total = len(commits)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    sliced = commits[offset : offset + page_size]

    return PaginatedCommitsResponse(
        items=[to_commit_list_item(c) for c in sliced],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{commit_hash}", response_model=CommitDetailResponse)
def get_commit_detail(
    repository_id: str,
    commit_hash: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    c = _find_commit(db, repository_id, commit_hash)

    analysis_resp = None
    if c.analysis:
        a = c.analysis
        analysis_resp = CommitAnalysisResponse(
            summary=a.summary,
            purpose=a.purpose,
            modules_affected=a.modules_affected_json or [],
            technical_changes=a.technical_changes_json or [],
            architectural_implications=a.architectural_implications_json or [],
            dependencies_changed=a.dependencies_changed_json or [],
            motivation_type=a.motivation_type,
            possible_motivation=a.possible_motivation,
            evidence=a.evidence_json or [],
            confidence=a.confidence,
            related_previous_commits=a.related_previous_commits_json or [],
            related_subsequent_commits=a.related_subsequent_commits_json or [],
            analysis_source=a.analysis_source,
        )

    files_resp = [
        ChangedFileResponse(
            id=cf.id,
            file_path=cf.file_path,
            old_path=cf.old_path,
            change_type=cf.change_type,
            module_name=cf.module_name,
            is_binary=cf.is_binary,
            is_dependency_file=cf.is_dependency_file,
            is_config_file=cf.is_config_file,
            insertions=cf.insertions,
            deletions=cf.deletions,
            diff_excerpt=cf.diff_excerpt,
        )
        for cf in c.changed_files
    ]

    base = to_commit_list_item(c)
    return CommitDetailResponse(
        **base.model_dump(),
        diff_summary=c.diff_summary,
        changed_files=files_resp,
        analysis=analysis_resp,
    )


@router.get("/{commit_hash}/diff", response_model=CommitDiffResponse)
def get_commit_diff(
    repository_id: str,
    commit_hash: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    c = _find_commit(db, repository_id, commit_hash)
    return CommitDiffResponse(
        commit_hash=c.commit_hash,
        short_hash=c.short_hash,
        subject=c.subject,
        files=[
            ChangedFileResponse(
                id=cf.id,
                file_path=cf.file_path,
                old_path=cf.old_path,
                change_type=cf.change_type,
                module_name=cf.module_name,
                is_binary=cf.is_binary,
                is_dependency_file=cf.is_dependency_file,
                is_config_file=cf.is_config_file,
                insertions=cf.insertions,
                deletions=cf.deletions,
                diff_excerpt=cf.diff_excerpt,
            )
            for cf in c.changed_files
        ],
    )
