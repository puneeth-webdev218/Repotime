"""Code Explorer, API endpoints, DB models, code relationships, execution flows, commit links, and Evolution Story endpoints."""

from collections import Counter
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.codebase import (
    CodeChunk,
    CodeDatabaseModel,
    CodeEndpoint,
    CodeRelationship,
    CommitRelationship,
    EvolutionStage,
    RepositoryFile,
)
from app.models.user import User
from app.schemas.codebase import (
    CodeChunkResponse,
    CodeDatabaseModelResponse,
    CodeEndpointResponse,
    CodeOverviewResponse,
    CodeRelationshipResponse,
    CommitRelationshipResponse,
    EvolutionStageResponse,
    RepositoryFileDetailResponse,
    RepositoryFileSummaryResponse,
)
from app.services.auth_service import require_repository_access

router = APIRouter(prefix="/api/repositories/{repository_id}", tags=["Code Intelligence"])


def _to_chunk_resp(ch: CodeChunk) -> CodeChunkResponse:
    return CodeChunkResponse(
        id=ch.id,
        file_path=ch.file_path,
        language=ch.language,
        module_name=ch.module_name,
        class_name=ch.class_name,
        symbol_name=ch.symbol_name,
        symbol_type=ch.symbol_type,
        start_line=ch.start_line,
        end_line=ch.end_line,
        signature=ch.signature,
        docstring=ch.docstring,
        calls=ch.calls_json or [],
        content=ch.content,
    )


@router.get("/code/overview", response_model=CodeOverviewResponse)
def get_code_overview(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)
    files = list(db.scalars(select(RepositoryFile).where(RepositoryFile.repository_id == repository_id)).all())
    rel_count = len(
        db.scalars(select(CodeRelationship.id).where(CodeRelationship.repository_id == repository_id)).all()
    )

    lang_counts = Counter(f.language for f in files)
    role_counts = Counter(f.role for f in files)
    modules = sorted({f.module_name for f in files})

    return CodeOverviewResponse(
        repository_id=repository_id,
        primary_language=repo.primary_language,
        detected_frameworks=repo.detected_frameworks_json or [],
        languages=[{"language": k, "count": v} for k, v in lang_counts.most_common()],
        roles=[{"role": k, "count": v} for k, v in role_counts.most_common()],
        modules=modules,
        total_source_files=repo.total_source_files or len(files),
        total_code_chunks=repo.total_code_chunks,
        total_endpoints=repo.total_endpoints,
        total_db_models=repo.total_db_models,
        total_relationships=rel_count,
        execution_flows=repo.execution_flows_json or [],
    )


@router.get("/code/files", response_model=List[RepositoryFileSummaryResponse])
def list_repository_files(
    repository_id: str,
    language: Optional[str] = None,
    role: Optional[str] = None,
    search: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    stmt = select(RepositoryFile).where(RepositoryFile.repository_id == repository_id).order_by(RepositoryFile.file_path)
    if language:
        stmt = stmt.where(RepositoryFile.language == language)
    if role:
        stmt = stmt.where(RepositoryFile.role == role)
    files = list(db.scalars(stmt).all())
    if search:
        q = search.lower()
        files = [f for f in files if q in f.file_path.lower() or q in f.module_name.lower()]

    return [
        RepositoryFileSummaryResponse(
            id=f.id,
            file_path=f.file_path,
            language=f.language,
            module_name=f.module_name,
            role=f.role,
            line_count=f.line_count,
            imports=f.imports_json or [],
            env_vars=f.env_vars_json or [],
            dependencies=f.dependencies_json or [],
        )
        for f in files
    ]


@router.get("/code/files/content", response_model=RepositoryFileDetailResponse)
def get_repository_file_detail(
    repository_id: str,
    path: str = Query(..., min_length=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    rf = db.scalar(
        select(RepositoryFile).where(
            RepositoryFile.repository_id == repository_id,
            RepositoryFile.file_path == path,
        )
    )
    if not rf:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Indexed source file not found.")

    chunks = list(
        db.scalars(
            select(CodeChunk)
            .where(CodeChunk.file_id == rf.id)
            .order_by(CodeChunk.start_line)
        ).all()
    )
    return RepositoryFileDetailResponse(
        id=rf.id,
        file_path=rf.file_path,
        language=rf.language,
        module_name=rf.module_name,
        role=rf.role,
        line_count=rf.line_count,
        imports=rf.imports_json or [],
        env_vars=rf.env_vars_json or [],
        dependencies=rf.dependencies_json or [],
        content_text=rf.content_text,
        chunks=[_to_chunk_resp(ch) for ch in chunks],
    )


@router.get("/code/endpoints", response_model=List[CodeEndpointResponse])
def list_code_endpoints(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    eps = list(
        db.scalars(
            select(CodeEndpoint)
            .where(CodeEndpoint.repository_id == repository_id)
            .order_by(CodeEndpoint.path, CodeEndpoint.method)
        ).all()
    )
    return [
        CodeEndpointResponse(
            id=ep.id,
            method=ep.method,
            path=ep.path,
            handler_name=ep.handler_name,
            file_path=ep.file_path,
            start_line=ep.start_line,
            end_line=ep.end_line,
            router_name=ep.router_name,
            auth_required=ep.auth_required,
            dependencies=ep.dependencies_json or [],
            service_calls=ep.service_calls_json or [],
            model_accesses=ep.model_accesses_json or [],
        )
        for ep in eps
    ]


@router.get("/code/models", response_model=List[CodeDatabaseModelResponse])
def list_code_db_models(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    models = list(
        db.scalars(
            select(CodeDatabaseModel)
            .where(CodeDatabaseModel.repository_id == repository_id)
            .order_by(CodeDatabaseModel.model_name)
        ).all()
    )
    return [
        CodeDatabaseModelResponse(
            id=m.id,
            model_name=m.model_name,
            table_name=m.table_name,
            orm_framework=m.orm_framework,
            file_path=m.file_path,
            start_line=m.start_line,
            end_line=m.end_line,
            fields=m.fields_json or [],
            relationships=m.relationships_json or [],
        )
        for m in models
    ]


@router.get("/code/relationships", response_model=List[CodeRelationshipResponse])
def list_code_relationships(
    repository_id: str,
    relationship_type: Optional[str] = None,
    limit: int = Query(default=200, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    stmt = select(CodeRelationship).where(CodeRelationship.repository_id == repository_id)
    if relationship_type:
        stmt = stmt.where(CodeRelationship.relationship_type == relationship_type)
    rels = list(db.scalars(stmt.limit(limit)).all())
    return [
        CodeRelationshipResponse(
            id=r.id,
            source_type=r.source_type,
            source_name=r.source_name,
            source_file=r.source_file,
            target_type=r.target_type,
            target_name=r.target_name,
            target_file=r.target_file,
            relationship_type=r.relationship_type,
            verification_status=r.verification_status,
            line_number=r.line_number,
        )
        for r in rels
    ]


@router.get("/evolution-story", response_model=List[EvolutionStageResponse])
def get_evolution_story(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    stages = list(
        db.scalars(
            select(EvolutionStage)
            .where(EvolutionStage.repository_id == repository_id)
            .order_by(EvolutionStage.stage_number)
        ).all()
    )
    return [
        EvolutionStageResponse(
            id=s.id,
            stage_number=s.stage_number,
            title=s.title,
            summary=s.summary,
            technical_implications=s.technical_implications,
            motivation_type=s.motivation_type,
            motivation=s.motivation,
            supporting_commits=s.supporting_commits_json or [],
            relevant_files=s.relevant_files_json or [],
            confidence=s.confidence,
        )
        for s in stages
    ]


@router.get("/commit-relationships", response_model=List[CommitRelationshipResponse])
def get_commit_relationships(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    rels = list(
        db.scalars(
            select(CommitRelationship).where(CommitRelationship.repository_id == repository_id)
        ).all()
    )
    return [
        CommitRelationshipResponse(
            id=r.id,
            source_commit_hash=r.source_commit_hash,
            target_commit_hash=r.target_commit_hash,
            relationship_type=r.relationship_type,
            shared_files=r.shared_files_json or [],
            shared_signals=r.shared_signals_json or [],
            confidence=r.confidence,
            evidence=r.evidence,
        )
        for r in rels
    ]
