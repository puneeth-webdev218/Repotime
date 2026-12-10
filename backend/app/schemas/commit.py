"""Commit, ChangedFile, CommitAnalysis, and Timeline schemas."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ChangedFileResponse(BaseModel):
    id: str
    file_path: str
    old_path: Optional[str] = None
    change_type: str
    module_name: str
    is_binary: bool
    is_dependency_file: bool
    is_config_file: bool
    insertions: int
    deletions: int
    diff_excerpt: Optional[str] = None


class CommitAnalysisResponse(BaseModel):
    summary: str
    purpose: str
    modules_affected: List[str] = Field(default_factory=list)
    technical_changes: List[str] = Field(default_factory=list)
    architectural_implications: List[str] = Field(default_factory=list)
    dependencies_changed: List[Dict[str, Any]] = Field(default_factory=list)
    motivation_type: str
    possible_motivation: str
    evidence: List[str] = Field(default_factory=list)
    confidence: str
    related_previous_commits: List[str] = Field(default_factory=list)
    related_subsequent_commits: List[str] = Field(default_factory=list)
    analysis_source: str


class CommitListItemResponse(BaseModel):
    id: str
    commit_hash: str
    short_hash: str
    parent_hashes: List[str] = Field(default_factory=list)
    is_merge: bool
    author_name: str
    author_email: str
    committed_at: datetime
    sequence_index: int
    subject: str
    message: str
    branches: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    pr_metadata: Optional[Dict[str, Any]] = None
    files_changed_count: int
    insertions: int
    deletions: int
    category: str
    is_architecturally_significant: bool
    dependency_changes: List[Dict[str, Any]] = Field(default_factory=list)
    structural_signals: List[str] = Field(default_factory=list)
    summary: Optional[str] = None
    confidence: Optional[str] = None


class CommitDetailResponse(CommitListItemResponse):
    diff_summary: str
    changed_files: List[ChangedFileResponse] = Field(default_factory=list)
    analysis: Optional[CommitAnalysisResponse] = None


class PaginatedCommitsResponse(BaseModel):
    items: List[CommitListItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CommitDiffResponse(BaseModel):
    commit_hash: str
    short_hash: str
    subject: str
    files: List[ChangedFileResponse]
