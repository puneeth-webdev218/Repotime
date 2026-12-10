"""CodeEmbedding model supporting native pgvector on PostgreSQL and JSON fallback on SQLite."""

import json
import uuid
from datetime import datetime, timezone
from typing import List

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.config import get_settings
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EmbeddingVectorType(TypeDecorator):
    """Uses pgvector Vector(dim) on PostgreSQL and JSON text on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, dim: int):
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        vec = [float(x) for x in value]
        if dialect.name == "postgresql":
            return vec
        return json.dumps(vec)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            return [float(x) for x in json.loads(value)]
        return [float(x) for x in value]


EMBEDDING_DIM = get_settings().embedding_dim


class CodeEmbedding(Base):
    __tablename__ = "code_embeddings"
    __table_args__ = (
        UniqueConstraint("repository_id", "content_hash", name="uq_embedding_repo_content_hash"),
        Index("ix_embeddings_repo_type", "repository_id", "source_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    commit_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("commits.id", ondelete="CASCADE"), nullable=True)
    code_chunk_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("code_chunks.id", ondelete="CASCADE"), nullable=True)

    source_type: Mapped[str] = mapped_column(String(40), nullable=False)  # code_chunk, commit, milestone, adr, file_summary
    source_ref_id: Mapped[str] = mapped_column(String(100), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(100), nullable=False)
    embedding: Mapped[List[float]] = mapped_column(EmbeddingVectorType(EMBEDDING_DIM), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    repository = relationship("Repository", back_populates="embeddings")
