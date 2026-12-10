"""Repository, ingestion job, and status schemas."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class RepositoryCreateRequest(BaseModel):
    source_type: str = Field(default="github_public", pattern=r"^(github_public|github_private|git_https|local)$")
    source_url: str = Field(min_length=2, max_length=1000)
    name: Optional[str] = Field(default=None, max_length=200)
    branch: Optional[str] = Field(default=None, max_length=150)
    auto_analyze: bool = True


class AnalyzeRepositoryRequest(BaseModel):
    force_reanalyze: bool = False
    max_commits: Optional[int] = Field(default=None, ge=1, le=2000)


class ProcessingJobResponse(BaseModel):
    id: str
    repository_id: str
    status: str
    progress_percent: int
    current_step: str
    processed_commits: int
    total_commits: int
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class RepositoryResponse(BaseModel):
    id: str
    owner_id: str
    name: str
    source_type: str
    source_url: str
    default_branch: str
    is_private: bool
    github_owner: Optional[str] = None
    github_repo: Optional[str] = None
    description: str
    primary_language: Optional[str] = None
    branches: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    status: str
    total_commits: int
    total_contributors: int
    total_files_touched: int
    detected_frameworks: List[str] = Field(default_factory=list)
    total_source_files: int = 0
    total_code_chunks: int = 0
    total_endpoints: int = 0
    total_db_models: int = 0
    execution_flows: List[Dict[str, Any]] = Field(default_factory=list)
    architecture_narrative: str
    health_summary: str
    health_observations: List[str] = Field(default_factory=list)
    analysis_mode: str
    last_analyzed_commit: Optional[str] = None
    last_analyzed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    latest_job: Optional[ProcessingJobResponse] = None
