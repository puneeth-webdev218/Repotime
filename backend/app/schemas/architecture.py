"""Architecture Milestone, Snapshot, Graph, and ADR schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ArchitectureMilestoneResponse(BaseModel):
    id: str
    commit_hash: str
    milestone_date: datetime
    sequence_order: int
    title: str
    milestone_type: str
    description: str
    previous_architecture: str
    new_architecture: str
    evidence: List[str] = Field(default_factory=list)
    benefits: List[str] = Field(default_factory=list)
    tradeoffs: List[str] = Field(default_factory=list)
    confidence: str
    analysis_source: str


class ArchitectureComponentResponse(BaseModel):
    id: str
    component_key: str
    name: str
    component_type: str
    description: str
    technologies: List[str] = Field(default_factory=list)
    evidence_files: List[str] = Field(default_factory=list)
    change_status: str
    position_x: int
    position_y: int


class ArchitectureRelationshipResponse(BaseModel):
    id: str
    source_key: str
    target_key: str
    protocol_or_label: str
    description: str
    evidence: List[str] = Field(default_factory=list)


class ArchitectureSnapshotResponse(BaseModel):
    id: str
    version_label: str
    version_order: int
    commit_hash: str
    snapshot_date: datetime
    summary: str
    components: List[ArchitectureComponentResponse] = Field(default_factory=list)
    relationships: List[ArchitectureRelationshipResponse] = Field(default_factory=list)


class ArchitectureOverviewResponse(BaseModel):
    repository_id: str
    narrative: str
    milestones_count: int
    snapshots_count: int
    latest_snapshot: Optional[ArchitectureSnapshotResponse] = None


class ADRResponse(BaseModel):
    id: str
    repository_id: str
    milestone_id: Optional[str] = None
    adr_number: int
    adr_code: str
    title: str
    decision_date: datetime
    status: str
    context: str
    decision: str
    alternatives: List[str] = Field(default_factory=list)
    consequences: List[str] = Field(default_factory=list)
    supporting_commits: List[str] = Field(default_factory=list)
    evidence_quality: str
    confidence: str
    is_user_edited: bool
    updated_at: datetime


class ADRUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=300)
    status: Optional[str] = Field(default=None, pattern=r"^(accepted|proposed|superseded|deprecated)$")
    context: Optional[str] = None
    decision: Optional[str] = None
    alternatives: Optional[List[str]] = None
    consequences: Optional[List[str]] = None
