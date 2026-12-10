"""Repository, RepositoryAccess, and RepositoryProcessingJob models."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Repository(Base):
    __tablename__ = "repositories"
    __table_args__ = (
        UniqueConstraint("owner_id", "canonical_identifier", name="uq_repo_owner_canonical"),
        Index("ix_repositories_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), default="github_public", nullable=False)  # github_public, github_private, git_https, local, upload
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    canonical_identifier: Mapped[str] = mapped_column(String(1000), nullable=False)
    default_branch: Mapped[str] = mapped_column(String(150), default="main", nullable=False)
    is_private: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # GitHub metadata
    github_owner: Mapped[str | None] = mapped_column(String(150), nullable=True)
    github_repo: Mapped[str | None] = mapped_column(String(150), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    primary_language: Mapped[str | None] = mapped_column(String(80), nullable=True)
    branches_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    tags_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    # Analysis state & AI summary
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)  # pending, processing, completed, failed
    total_commits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_contributors: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_files_touched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detected_frameworks_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    total_source_files: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_code_chunks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_endpoints: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_db_models: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    execution_flows_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    architecture_narrative: Mapped[str] = mapped_column(Text, default="", nullable=False)
    health_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    health_observations_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    analysis_mode: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)  # llm, evidence_only
    last_analyzed_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner = relationship("User", back_populates="repositories")
    access_entries = relationship("RepositoryAccess", back_populates="repository", cascade="all, delete-orphan")
    commits = relationship("Commit", back_populates="repository", cascade="all, delete-orphan")
    milestones = relationship("ArchitectureMilestone", back_populates="repository", cascade="all, delete-orphan")
    snapshots = relationship("ArchitectureSnapshot", back_populates="repository", cascade="all, delete-orphan")
    adrs = relationship("ArchitectureDecisionRecord", back_populates="repository", cascade="all, delete-orphan")
    embeddings = relationship("CodeEmbedding", back_populates="repository", cascade="all, delete-orphan")
    chat_sessions = relationship("ChatSession", back_populates="repository", cascade="all, delete-orphan")
    jobs = relationship("RepositoryProcessingJob", back_populates="repository", cascade="all, delete-orphan")
    source_files = relationship("RepositoryFile", back_populates="repository", cascade="all, delete-orphan")
    code_chunks = relationship("CodeChunk", back_populates="repository", cascade="all, delete-orphan")
    code_endpoints = relationship("CodeEndpoint", back_populates="repository", cascade="all, delete-orphan")
    code_db_models = relationship("CodeDatabaseModel", back_populates="repository", cascade="all, delete-orphan")
    code_relationships = relationship("CodeRelationship", back_populates="repository", cascade="all, delete-orphan")
    commit_relationships = relationship("CommitRelationship", back_populates="repository", cascade="all, delete-orphan")
    evolution_stages = relationship("EvolutionStage", back_populates="repository", cascade="all, delete-orphan")


class RepositoryAccess(Base):
    __tablename__ = "repository_access"
    __table_args__ = (
        UniqueConstraint("repository_id", "user_id", name="uq_repo_access_user"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(30), default="owner", nullable=False)  # owner, editor, viewer
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="access_entries")
    user = relationship("User", back_populates="access_entries")


class RepositoryProcessingJob(Base):
    __tablename__ = "repository_processing_jobs"
    __table_args__ = (
        Index("ix_processing_jobs_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="queued", nullable=False)  # queued, cloning, extracting, analyzing_commits, detecting_architecture, embedding, completed, failed
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_step: Mapped[str] = mapped_column(String(255), default="Queued for ingestion", nullable=False)
    processed_commits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_commits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="jobs")
