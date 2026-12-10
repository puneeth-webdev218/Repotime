"""Repository registration, ingestion triggering, status polling, and deletion endpoints."""

from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models.repository import Repository, RepositoryAccess, RepositoryProcessingJob
from app.models.user import User
from app.schemas.repository import (
    AnalyzeRepositoryRequest,
    ProcessingJobResponse,
    RepositoryCreateRequest,
    RepositoryResponse,
)
from app.services.auth_service import require_repository_access
from app.utils.security import validate_git_source
from app.workers.ingestion_worker import run_repository_ingestion_job

router = APIRouter(prefix="/api/repositories", tags=["Repositories"])


def _to_job_response(job: Optional[RepositoryProcessingJob]) -> Optional[ProcessingJobResponse]:
    if not job:
        return None
    return ProcessingJobResponse(
        id=job.id,
        repository_id=job.repository_id,
        status=job.status,
        progress_percent=job.progress_percent,
        current_step=job.current_step,
        processed_commits=job.processed_commits,
        total_commits=job.total_commits,
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _to_repo_response(db: Session, repo: Repository) -> RepositoryResponse:
    latest_job = db.scalar(
        select(RepositoryProcessingJob)
        .where(RepositoryProcessingJob.repository_id == repo.id)
        .order_by(desc(RepositoryProcessingJob.created_at))
        .limit(1)
    )
    return RepositoryResponse(
        id=repo.id,
        owner_id=repo.owner_id,
        name=repo.name,
        source_type=repo.source_type,
        source_url=repo.source_url,
        default_branch=repo.default_branch,
        is_private=repo.is_private,
        github_owner=repo.github_owner,
        github_repo=repo.github_repo,
        description=repo.description,
        primary_language=repo.primary_language,
        branches=repo.branches_json or [],
        tags=repo.tags_json or [],
        status=repo.status,
        total_commits=repo.total_commits,
        total_contributors=repo.total_contributors,
        total_files_touched=repo.total_files_touched,
        detected_frameworks=repo.detected_frameworks_json or [],
        total_source_files=repo.total_source_files,
        total_code_chunks=repo.total_code_chunks,
        total_endpoints=repo.total_endpoints,
        total_db_models=repo.total_db_models,
        execution_flows=repo.execution_flows_json or [],
        architecture_narrative=repo.architecture_narrative,
        health_summary=repo.health_summary,
        health_observations=repo.health_observations_json or [],
        analysis_mode=repo.analysis_mode,
        last_analyzed_commit=repo.last_analyzed_commit,
        last_analyzed_at=repo.last_analyzed_at,
        created_at=repo.created_at,
        updated_at=repo.updated_at,
        latest_job=_to_job_response(latest_job),
    )


@router.post("", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
def create_repository(
    payload: RepositoryCreateRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    try:
        canonical_url, gh_owner, gh_repo = validate_git_source(
            payload.source_type,
            payload.source_url,
            allow_local=settings.allow_local_repo_paths,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if payload.source_type == "github_private" and not current_user.github_token_encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connect your GitHub account or Personal Access Token in Settings before adding a private repository.",
        )

    existing = db.scalar(
        select(Repository).where(
            Repository.owner_id == current_user.id,
            Repository.canonical_identifier == canonical_url,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This repository has already been added to your workspace.",
        )

    inferred_name = (
        payload.name.strip()
        if payload.name
        else (f"{gh_owner}/{gh_repo}" if gh_owner and gh_repo else Path(canonical_url).name or "repository")
    )

    repo = Repository(
        owner_id=current_user.id,
        name=inferred_name[:200],
        source_type=payload.source_type,
        source_url=canonical_url,
        canonical_identifier=canonical_url,
        default_branch=(payload.branch or "main").strip(),
        is_private=payload.source_type == "github_private",
        github_owner=gh_owner,
        github_repo=gh_repo,
        status="pending",
        analysis_mode="pending",
    )
    db.add(repo)
    db.flush()

    db.add(
        RepositoryAccess(
            repository_id=repo.id,
            user_id=current_user.id,
            role="owner",
        )
    )

    if payload.auto_analyze:
        job = RepositoryProcessingJob(
            repository_id=repo.id,
            status="queued",
            progress_percent=0,
            current_step="Queued for cloning and historical analysis",
        )
        db.add(job)
        repo.status = "processing"
        db.commit()
        background_tasks.add_task(
            run_repository_ingestion_job,
            repo.id,
            job.id,
            current_user.id,
            False,
            None,
        )
    else:
        db.commit()

    db.refresh(repo)
    return _to_repo_response(db, repo)


@router.get("", response_model=List[RepositoryResponse])
def list_repositories(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repos = db.scalars(
        select(Repository)
        .where(Repository.owner_id == current_user.id)
        .order_by(desc(Repository.created_at))
    ).all()
    return [_to_repo_response(db, r) for r in repos]


@router.get("/{repository_id}", response_model=RepositoryResponse)
def get_repository(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)
    return _to_repo_response(db, repo)


@router.delete("/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repository(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)
    if repo.owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the repository owner can delete it.")
    db.delete(repo)
    db.commit()


@router.post("/{repository_id}/analyze", response_model=ProcessingJobResponse, status_code=status.HTTP_202_ACCEPTED)
def trigger_analysis(
    repository_id: str,
    background_tasks: BackgroundTasks,
    payload: AnalyzeRepositoryRequest = AnalyzeRepositoryRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)

    active_job = db.scalar(
        select(RepositoryProcessingJob)
        .where(
            RepositoryProcessingJob.repository_id == repo.id,
            RepositoryProcessingJob.status.in_(
                ["queued", "cloning", "extracting", "indexing_code", "analyzing_commits", "detecting_architecture", "embedding"]
            ),
        )
        .order_by(desc(RepositoryProcessingJob.created_at))
        .limit(1)
    )
    if active_job:
        return _to_job_response(active_job)

    job = RepositoryProcessingJob(
        repository_id=repo.id,
        status="queued",
        progress_percent=0,
        current_step="Queued for analysis",
    )
    repo.status = "processing"
    db.add(job)
    db.add(repo)
    db.commit()
    db.refresh(job)

    background_tasks.add_task(
        run_repository_ingestion_job,
        repo.id,
        job.id,
        current_user.id,
        payload.force_reanalyze,
        payload.max_commits,
    )
    return _to_job_response(job)


@router.get("/{repository_id}/status", response_model=ProcessingJobResponse)
def get_repository_status(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)
    latest_job = db.scalar(
        select(RepositoryProcessingJob)
        .where(RepositoryProcessingJob.repository_id == repo.id)
        .order_by(desc(RepositoryProcessingJob.created_at))
        .limit(1)
    )
    if not latest_job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No processing job found for this repository.")
    return _to_job_response(latest_job)
