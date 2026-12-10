"""Commit, ChangedFile, and CommitAnalysis models."""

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


class Commit(Base):
    __tablename__ = "commits"
    __table_args__ = (
        UniqueConstraint("repository_id", "commit_hash", name="uq_commit_repo_hash"),
        Index("ix_commits_repo_date", "repository_id", "committed_at"),
        Index("ix_commits_repo_category", "repository_id", "category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)

    commit_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    short_hash: Mapped[str] = mapped_column(String(12), nullable=False)
    parent_hashes_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_merge: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    author_name: Mapped[str] = mapped_column(String(200), nullable=False)
    author_email: Mapped[str] = mapped_column(String(255), nullable=False)
    committed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sequence_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0 = oldest in history

    message: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    branches_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    tags_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    pr_metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    files_changed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    insertions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deletions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    category: Mapped[str] = mapped_column(String(40), default="chore", nullable=False)
    is_architecturally_significant: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dependency_changes_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    structural_signals_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    diff_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="commits")
    changed_files = relationship("ChangedFile", back_populates="commit", cascade="all, delete-orphan")
    analysis = relationship("CommitAnalysis", back_populates="commit", uselist=False, cascade="all, delete-orphan")


class ChangedFile(Base):
    __tablename__ = "changed_files"
    __table_args__ = (
        Index("ix_changed_files_commit", "commit_id"),
        Index("ix_changed_files_path", "file_path"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    commit_id: Mapped[str] = mapped_column(String(36), ForeignKey("commits.id", ondelete="CASCADE"), nullable=False)

    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    old_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    change_type: Mapped[str] = mapped_column(String(20), nullable=False)  # added, modified, deleted, renamed
    module_name: Mapped[str] = mapped_column(String(255), default="root", nullable=False)
    is_binary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_dependency_file: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_config_file: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    insertions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deletions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    diff_excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)

    commit = relationship("Commit", back_populates="changed_files")


class CommitAnalysis(Base):
    __tablename__ = "commit_analyses"
    __table_args__ = (
        UniqueConstraint("commit_id", name="uq_commit_analysis_commit"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    commit_id: Mapped[str] = mapped_column(String(36), ForeignKey("commits.id", ondelete="CASCADE"), nullable=False)

    summary: Mapped[str] = mapped_column(Text, nullable=False)
    purpose: Mapped[str] = mapped_column(Text, default="", nullable=False)
    modules_affected_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    technical_changes_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    architectural_implications_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    dependencies_changed_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    motivation_type: Mapped[str] = mapped_column(String(30), default="unknown", nullable=False)  # documented, inferred, unknown
    possible_motivation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)

    related_previous_commits_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    related_subsequent_commits_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    analysis_source: Mapped[str] = mapped_column(String(30), default="llm", nullable=False)  # llm, evidence_only

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    commit = relationship("Commit", back_populates="analysis")
