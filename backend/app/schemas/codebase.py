"""Pydantic schemas for source code exploration, execution flows, commit links, and evolution story."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class RepositoryFileSummaryResponse(BaseModel):
    id: str
    file_path: str
    language: str
    module_name: str
    role: str
    line_count: int
    imports: List[str] = Field(default_factory=list)
    env_vars: List[str] = Field(default_factory=list)
    dependencies: List[str] = Field(default_factory=list)


class CodeChunkResponse(BaseModel):
    id: str
    file_path: str
    language: str
    module_name: str
    class_name: Optional[str] = None
    symbol_name: str
    symbol_type: str
    start_line: int
    end_line: int
    signature: str
    docstring: str
    calls: List[str] = Field(default_factory=list)
    content: str


class RepositoryFileDetailResponse(RepositoryFileSummaryResponse):
    content_text: str
    chunks: List[CodeChunkResponse] = Field(default_factory=list)


class CodeEndpointResponse(BaseModel):
    id: str
    method: str
    path: str
    handler_name: str
    file_path: str
    start_line: int
    end_line: int
    router_name: str
    auth_required: bool
    dependencies: List[str] = Field(default_factory=list)
    service_calls: List[str] = Field(default_factory=list)
    model_accesses: List[str] = Field(default_factory=list)


class CodeDatabaseModelResponse(BaseModel):
    id: str
    model_name: str
    table_name: str
    orm_framework: str
    file_path: str
    start_line: int
    end_line: int
    fields: List[Dict[str, Any]] = Field(default_factory=list)
    relationships: List[Dict[str, Any]] = Field(default_factory=list)


class CodeRelationshipResponse(BaseModel):
    id: str
    source_type: str
    source_name: str
    source_file: str
    target_type: str
    target_name: str
    target_file: str
    relationship_type: str
    verification_status: str
    line_number: Optional[int] = None


class CodeOverviewResponse(BaseModel):
    repository_id: str
    primary_language: Optional[str] = None
    detected_frameworks: List[str] = Field(default_factory=list)
    languages: List[Dict[str, Any]] = Field(default_factory=list)
    roles: List[Dict[str, Any]] = Field(default_factory=list)
    modules: List[str] = Field(default_factory=list)
    total_source_files: int
    total_code_chunks: int
    total_endpoints: int
    total_db_models: int
    total_relationships: int
    execution_flows: List[Dict[str, Any]] = Field(default_factory=list)


class CommitRelationshipResponse(BaseModel):
    id: str
    source_commit_hash: str
    target_commit_hash: str
    relationship_type: str
    shared_files: List[str] = Field(default_factory=list)
    shared_signals: List[str] = Field(default_factory=list)
    confidence: str
    evidence: str


class EvolutionStageResponse(BaseModel):
    id: str
    stage_number: int
    title: str
    summary: str
    technical_implications: str
    motivation_type: str
    motivation: str
    supporting_commits: List[str] = Field(default_factory=list)
    relevant_files: List[str] = Field(default_factory=list)
    confidence: str
