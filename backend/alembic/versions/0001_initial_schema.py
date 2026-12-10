"""Initial RepoTime schema with pgvector support.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

from app.config import get_settings
from app.models.embedding import EmbeddingVectorType

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("username", sa.String(100), nullable=False, unique=True),
        sa.Column("full_name", sa.String(150), nullable=False, server_default=""),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("github_id", sa.String(64), nullable=True, unique=True),
        sa.Column("github_username", sa.String(100), nullable=True),
        sa.Column("github_token_encrypted", sa.Text(), nullable=True),
        sa.Column("preferred_llm_provider", sa.String(50), nullable=True),
        sa.Column("preferred_llm_model", sa.String(100), nullable=True),
        sa.Column("llm_api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_username", "users", ["username"])

    op.create_table(
        "repositories",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("source_url", sa.String(1000), nullable=False),
        sa.Column("canonical_identifier", sa.String(1000), nullable=False),
        sa.Column("default_branch", sa.String(150), nullable=False),
        sa.Column("is_private", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("github_owner", sa.String(150), nullable=True),
        sa.Column("github_repo", sa.String(150), nullable=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("primary_language", sa.String(80), nullable=True),
        sa.Column("branches_json", sa.JSON(), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("total_commits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_contributors", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_files_touched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("architecture_narrative", sa.Text(), nullable=False, server_default=""),
        sa.Column("health_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("health_observations_json", sa.JSON(), nullable=False),
        sa.Column("analysis_mode", sa.String(40), nullable=False),
        sa.Column("last_analyzed_commit", sa.String(64), nullable=True),
        sa.Column("last_analyzed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "canonical_identifier", name="uq_repo_owner_canonical"),
    )
    op.create_index("ix_repositories_owner_created", "repositories", ["owner_id", "created_at"])

    op.create_table(
        "repository_access",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "user_id", name="uq_repo_access_user"),
    )

    op.create_table(
        "repository_processing_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=False),
        sa.Column("current_step", sa.String(255), nullable=False),
        sa.Column("processed_commits", sa.Integer(), nullable=False),
        sa.Column("total_commits", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "commits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("commit_hash", sa.String(64), nullable=False),
        sa.Column("short_hash", sa.String(12), nullable=False),
        sa.Column("parent_hashes_json", sa.JSON(), nullable=False),
        sa.Column("is_merge", sa.Boolean(), nullable=False),
        sa.Column("author_name", sa.String(200), nullable=False),
        sa.Column("author_email", sa.String(255), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sequence_index", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("subject", sa.String(500), nullable=False),
        sa.Column("branches_json", sa.JSON(), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("pr_metadata_json", sa.JSON(), nullable=True),
        sa.Column("files_changed_count", sa.Integer(), nullable=False),
        sa.Column("insertions", sa.Integer(), nullable=False),
        sa.Column("deletions", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("is_architecturally_significant", sa.Boolean(), nullable=False),
        sa.Column("dependency_changes_json", sa.JSON(), nullable=False),
        sa.Column("structural_signals_json", sa.JSON(), nullable=False),
        sa.Column("diff_summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "commit_hash", name="uq_commit_repo_hash"),
    )
    op.create_index("ix_commits_repo_date", "commits", ["repository_id", "committed_at"])

    op.create_table(
        "changed_files",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("commit_id", sa.String(36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.String(1000), nullable=False),
        sa.Column("old_path", sa.String(1000), nullable=True),
        sa.Column("change_type", sa.String(20), nullable=False),
        sa.Column("module_name", sa.String(255), nullable=False),
        sa.Column("is_binary", sa.Boolean(), nullable=False),
        sa.Column("is_dependency_file", sa.Boolean(), nullable=False),
        sa.Column("is_config_file", sa.Boolean(), nullable=False),
        sa.Column("insertions", sa.Integer(), nullable=False),
        sa.Column("deletions", sa.Integer(), nullable=False),
        sa.Column("diff_excerpt", sa.Text(), nullable=False),
    )

    op.create_table(
        "commit_analyses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("commit_id", sa.String(36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("modules_affected_json", sa.JSON(), nullable=False),
        sa.Column("technical_changes_json", sa.JSON(), nullable=False),
        sa.Column("architectural_implications_json", sa.JSON(), nullable=False),
        sa.Column("dependencies_changed_json", sa.JSON(), nullable=False),
        sa.Column("motivation_type", sa.String(30), nullable=False),
        sa.Column("possible_motivation", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(20), nullable=False),
        sa.Column("related_previous_commits_json", sa.JSON(), nullable=False),
        sa.Column("related_subsequent_commits_json", sa.JSON(), nullable=False),
        sa.Column("analysis_source", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "architecture_milestones",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("commit_id", sa.String(36), sa.ForeignKey("commits.id", ondelete="SET NULL"), nullable=True),
        sa.Column("commit_hash", sa.String(64), nullable=False),
        sa.Column("milestone_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sequence_order", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("milestone_type", sa.String(80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("previous_architecture", sa.Text(), nullable=False),
        sa.Column("new_architecture", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("benefits_json", sa.JSON(), nullable=False),
        sa.Column("tradeoffs_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(20), nullable=False),
        sa.Column("analysis_source", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "architecture_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("commit_id", sa.String(36), sa.ForeignKey("commits.id", ondelete="SET NULL"), nullable=True),
        sa.Column("version_label", sa.String(100), nullable=False),
        sa.Column("version_order", sa.Integer(), nullable=False),
        sa.Column("commit_hash", sa.String(64), nullable=False),
        sa.Column("snapshot_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "architecture_components",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("snapshot_id", sa.String(36), sa.ForeignKey("architecture_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("component_key", sa.String(120), nullable=False),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("component_type", sa.String(60), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("technologies_json", sa.JSON(), nullable=False),
        sa.Column("evidence_files_json", sa.JSON(), nullable=False),
        sa.Column("change_status", sa.String(20), nullable=False),
        sa.Column("position_x", sa.Integer(), nullable=False),
        sa.Column("position_y", sa.Integer(), nullable=False),
    )

    op.create_table(
        "architecture_relationships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("snapshot_id", sa.String(36), sa.ForeignKey("architecture_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_key", sa.String(120), nullable=False),
        sa.Column("target_key", sa.String(120), nullable=False),
        sa.Column("protocol_or_label", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
    )

    op.create_table(
        "architecture_decision_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("milestone_id", sa.String(36), sa.ForeignKey("architecture_milestones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("adr_number", sa.Integer(), nullable=False),
        sa.Column("adr_code", sa.String(30), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("decision_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("context", sa.Text(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("alternatives_json", sa.JSON(), nullable=False),
        sa.Column("consequences_json", sa.JSON(), nullable=False),
        sa.Column("supporting_commits_json", sa.JSON(), nullable=False),
        sa.Column("evidence_quality", sa.String(30), nullable=False),
        sa.Column("confidence", sa.String(20), nullable=False),
        sa.Column("is_user_edited", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    dim = get_settings().embedding_dim
    op.create_table(
        "code_embeddings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("commit_id", sa.String(36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=True),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("source_ref_id", sa.String(100), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("embedding_model", sa.String(100), nullable=False),
        sa.Column("embedding", EmbeddingVectorType(dim), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "content_hash", name="uq_embedding_repo_content_hash"),
    )

    op.create_table(
        "chat_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("confidence", sa.String(20), nullable=True),
        sa.Column("evidence_quality", sa.String(30), nullable=True),
        sa.Column("citations_json", sa.JSON(), nullable=False),
        sa.Column("missing_evidence_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in [
        "chat_messages",
        "chat_sessions",
        "code_embeddings",
        "architecture_decision_records",
        "architecture_relationships",
        "architecture_components",
        "architecture_snapshots",
        "architecture_milestones",
        "commit_analyses",
        "changed_files",
        "commits",
        "repository_processing_jobs",
        "repository_access",
        "repositories",
        "users",
    ]:
        op.drop_table(table)
