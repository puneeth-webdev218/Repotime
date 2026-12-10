"""Analytics, Timeline, and Commit Comparison schemas."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.architecture import ArchitectureMilestoneResponse, ArchitectureSnapshotResponse
from app.schemas.commit import CommitListItemResponse


class TimelineResponse(BaseModel):
    repository_id: str
    commits: List[CommitListItemResponse]
    milestones: List[ArchitectureMilestoneResponse]
    snapshots: List[ArchitectureSnapshotResponse]
    authors: List[str]
    branches: List[str]
    categories: List[str]


class ModuleChurnItem(BaseModel):
    module: str
    commits_count: int
    insertions: int
    deletions: int
    churn: int


class ContributorActivityItem(BaseModel):
    author_name: str
    author_email: str
    commits_count: int
    insertions: int
    deletions: int


class ActivityBucketItem(BaseModel):
    period: str
    commits: int
    insertions: int
    deletions: int


class CategoryBreakdownItem(BaseModel):
    category: str
    count: int


class AnalyticsResponse(BaseModel):
    repository_id: str
    total_commits: int
    total_contributors: int
    branches_count: int
    tags_count: int
    files_modified_total: int
    milestones_count: int
    dependency_changes_count: int
    refactoring_count: int
    total_insertions: int
    total_deletions: int
    most_changed_modules: List[ModuleChurnItem]
    most_active_contributors: List[ContributorActivityItem]
    commit_activity_over_time: List[ActivityBucketItem]
    category_breakdown: List[CategoryBreakdownItem]
    releases: List[Dict[str, Any]]
    health_summary: str
    health_observations: List[str]


class CommitComparisonResponse(BaseModel):
    repository_id: str
    base_commit: CommitListItemResponse
    target_commit: CommitListItemResponse
    commits_between_count: int
    changed_files: List[Dict[str, Any]]
    added_modules: List[str]
    removed_modules: List[str]
    dependency_changes: List[Dict[str, Any]]
    architectural_differences: List[str]
    api_and_schema_changes: List[str]
    risk_or_impact_notes: List[str]
    ai_explanation: str
    confidence: str
    analysis_source: str
