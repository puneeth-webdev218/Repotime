"""ArchitectureMilestone, ArchitectureSnapshot, ArchitectureComponent, ArchitectureRelationship, and ADR models."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ArchitectureMilestone(Base):
    __tablename__ = "architecture_milestones"
    __table_args__ = (
        Index("ix_milestones_repo_date", "repository_id", "milestone_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    commit_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("commits.id", ondelete="SET NULL"), nullable=True)

    commit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    milestone_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sequence_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    milestone_type: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    previous_architecture: Mapped[str] = mapped_column(Text, default="", nullable=False)
    new_architecture: Mapped[str] = mapped_column(Text, default="", nullable=False)

    evidence_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    benefits_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    tradeoffs_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    analysis_source: Mapped[str] = mapped_column(String(30), default="llm", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="milestones")


class ArchitectureSnapshot(Base):
    __tablename__ = "architecture_snapshots"
    __table_args__ = (
        Index("ix_snapshots_repo_order", "repository_id", "version_order"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    commit_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("commits.id", ondelete="SET NULL"), nullable=True)

    version_label: Mapped[str] = mapped_column(String(100), nullable=False)
    version_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    commit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="snapshots")
    components = relationship("ArchitectureComponent", back_populates="snapshot", cascade="all, delete-orphan")
    relationships = relationship("ArchitectureRelationship", back_populates="snapshot", cascade="all, delete-orphan")


class ArchitectureComponent(Base):
    __tablename__ = "architecture_components"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    snapshot_id: Mapped[str] = mapped_column(String(36), ForeignKey("architecture_snapshots.id", ondelete="CASCADE"), nullable=False, index=True)

    component_key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    component_type: Mapped[str] = mapped_column(String(60), nullable=False)  # frontend, backend, gateway, auth, database, cache, broker, service, infra, external
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    technologies_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    evidence_files_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    change_status: Mapped[str] = mapped_column(String(20), default="existing", nullable=False)  # added, modified, existing, removed
    position_x: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    position_y: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    snapshot = relationship("ArchitectureSnapshot", back_populates="components")


class ArchitectureRelationship(Base):
    __tablename__ = "architecture_relationships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    snapshot_id: Mapped[str] = mapped_column(String(36), ForeignKey("architecture_snapshots.id", ondelete="CASCADE"), nullable=False, index=True)

    source_key: Mapped[str] = mapped_column(String(120), nullable=False)
    target_key: Mapped[str] = mapped_column(String(120), nullable=False)
    protocol_or_label: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    snapshot = relationship("ArchitectureSnapshot", back_populates="relationships")


class ArchitectureDecisionRecord(Base):
    __tablename__ = "architecture_decision_records"
    __table_args__ = (
        Index("ix_adrs_repo_num", "repository_id", "adr_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    milestone_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("architecture_milestones.id", ondelete="SET NULL"), nullable=True)

    adr_number: Mapped[int] = mapped_column(Integer, nullable=False)
    adr_code: Mapped[str] = mapped_column(String(30), nullable=False)  # e.g., ADR-001
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    decision_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="accepted", nullable=False)  # accepted, proposed, superseded, deprecated

    context: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    alternatives_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    consequences_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    supporting_commits_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    evidence_quality: Mapped[str] = mapped_column(String(30), default="mixed", nullable=False)  # documented, mixed, inferred
    confidence: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    is_user_edited: Mapped[bool] = mapped_column(default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="adrs")
