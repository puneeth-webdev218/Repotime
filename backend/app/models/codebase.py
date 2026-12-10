"""Source code intelligence, relationship graph, cross-commit links, and evolution stage models."""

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


class RepositoryFile(Base):
    __tablename__ = "repository_files"
    __table_args__ = (
        UniqueConstraint("repository_id", "file_path", name="uq_repo_file_path"),
        Index("ix_repo_files_repo_lang", "repository_id", "language"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)

    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    language: Mapped[str] = mapped_column(String(60), default="unknown", nullable=False)
    module_name: Mapped[str] = mapped_column(String(255), default="root", nullable=False)
    role: Mapped[str] = mapped_column(String(60), default="module", nullable=False)  # route, service, model, schema, component, hook, config, test, doc, utility, infra
    line_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    imports_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    env_vars_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    dependencies_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="source_files")
    chunks = relationship("CodeChunk", back_populates="source_file", cascade="all, delete-orphan")


class CodeChunk(Base):
    __tablename__ = "code_chunks"
    __table_args__ = (
        Index("ix_code_chunks_repo_path", "repository_id", "file_path"),
        Index("ix_code_chunks_repo_symbol", "repository_id", "symbol_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    file_id: Mapped[str] = mapped_column(String(36), ForeignKey("repository_files.id", ondelete="CASCADE"), nullable=False)

    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    language: Mapped[str] = mapped_column(String(60), nullable=False)
    module_name: Mapped[str] = mapped_column(String(255), default="root", nullable=False)
    class_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    symbol_name: Mapped[str] = mapped_column(String(255), nullable=False)
    symbol_type: Mapped[str] = mapped_column(String(60), nullable=False)  # function, method, class, endpoint, db_model, react_component, config_block, module_chunk
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    signature: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    docstring: Mapped[str] = mapped_column(Text, default="", nullable=False)

    imports_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    dependencies_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    calls_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="code_chunks")
    source_file = relationship("RepositoryFile", back_populates="chunks")


class CodeEndpoint(Base):
    __tablename__ = "code_endpoints"
    __table_args__ = (
        Index("ix_code_endpoints_repo", "repository_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)

    method: Mapped[str] = mapped_column(String(16), nullable=False)
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    handler_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    router_name: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    auth_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dependencies_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    service_calls_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    model_accesses_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="code_endpoints")


class CodeDatabaseModel(Base):
    __tablename__ = "code_database_models"
    __table_args__ = (
        Index("ix_code_db_models_repo", "repository_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)

    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    table_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    orm_framework: Mapped[str] = mapped_column(String(80), default="SQLAlchemy", nullable=False)
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    fields_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    relationships_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="code_db_models")


class CodeRelationship(Base):
    __tablename__ = "code_relationships"
    __table_args__ = (
        Index("ix_code_rels_repo_type", "repository_id", "relationship_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)

    source_type: Mapped[str] = mapped_column(String(60), nullable=False)  # module, function, endpoint, component, service, model
    source_name: Mapped[str] = mapped_column(String(300), nullable=False)
    source_file: Mapped[str] = mapped_column(String(1000), nullable=False)
    target_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target_name: Mapped[str] = mapped_column(String(300), nullable=False)
    target_file: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(60), nullable=False)  # imports, calls, exposes_endpoint, uses_service, accesses_model, frontend_calls_api, model_relationship, uses_dependency
    verification_status: Mapped[str] = mapped_column(String(30), default="statically_verified", nullable=False)  # statically_verified, inferred
    line_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="code_relationships")


class CommitRelationship(Base):
    __tablename__ = "commit_relationships"
    __table_args__ = (
        Index("ix_commit_rels_repo", "repository_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)

    source_commit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    target_commit_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(40), nullable=False)  # introduced_by, modified_by, replaced_by, depends_on, refactored_by, extended_by, removed_by
    shared_files_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    shared_signals_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="commit_relationships")


class EvolutionStage(Base):
    __tablename__ = "evolution_stages"
    __table_args__ = (
        Index("ix_evolution_stages_repo_num", "repository_id", "stage_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)

    stage_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    technical_implications: Mapped[str] = mapped_column(Text, default="", nullable=False)
    motivation_type: Mapped[str] = mapped_column(String(30), default="inferred", nullable=False)  # documented, inferred, unknown
    motivation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    supporting_commits_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    relevant_files_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="evolution_stages")
