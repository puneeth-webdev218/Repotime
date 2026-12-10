"""Add source code intelligence, relationship graph, cross-commit links, and evolution stages.

Revision ID: 0002_code_intelligence
Revises: 0001_initial_schema
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_code_intelligence"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("repositories", sa.Column("detected_frameworks_json", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("repositories", sa.Column("total_source_files", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("repositories", sa.Column("total_code_chunks", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("repositories", sa.Column("total_endpoints", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("repositories", sa.Column("total_db_models", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("repositories", sa.Column("execution_flows_json", sa.JSON(), nullable=False, server_default="[]"))

    op.add_column("chat_messages", sa.Column("question_type", sa.String(50), nullable=True))
    op.add_column("chat_messages", sa.Column("code_references_json", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("chat_messages", sa.Column("execution_flow_json", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("chat_messages", sa.Column("retrieved_files_json", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("chat_messages", sa.Column("follow_up_questions_json", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("chat_messages", sa.Column("related_symbols_json", sa.JSON(), nullable=False, server_default="[]"))

    op.create_table(
        "repository_files",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.String(1000), nullable=False),
        sa.Column("language", sa.String(60), nullable=False),
        sa.Column("module_name", sa.String(255), nullable=False),
        sa.Column("role", sa.String(60), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("imports_json", sa.JSON(), nullable=False),
        sa.Column("env_vars_json", sa.JSON(), nullable=False),
        sa.Column("dependencies_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "file_path", name="uq_repo_file_path"),
    )
    op.create_index("ix_repo_files_repo_lang", "repository_files", ["repository_id", "language"])

    op.create_table(
        "code_chunks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_id", sa.String(36), sa.ForeignKey("repository_files.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.String(1000), nullable=False),
        sa.Column("language", sa.String(60), nullable=False),
        sa.Column("module_name", sa.String(255), nullable=False),
        sa.Column("class_name", sa.String(255), nullable=True),
        sa.Column("symbol_name", sa.String(255), nullable=False),
        sa.Column("symbol_type", sa.String(60), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("signature", sa.String(500), nullable=False),
        sa.Column("docstring", sa.Text(), nullable=False),
        sa.Column("imports_json", sa.JSON(), nullable=False),
        sa.Column("dependencies_json", sa.JSON(), nullable=False),
        sa.Column("calls_json", sa.JSON(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_code_chunks_repo_path", "code_chunks", ["repository_id", "file_path"])
    op.create_index("ix_code_chunks_repo_symbol", "code_chunks", ["repository_id", "symbol_name"])

    op.add_column(
        "code_embeddings",
        sa.Column("code_chunk_id", sa.String(36), sa.ForeignKey("code_chunks.id", ondelete="CASCADE"), nullable=True),
    )

    op.create_table(
        "code_endpoints",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("path", sa.String(500), nullable=False),
        sa.Column("handler_name", sa.String(255), nullable=False),
        sa.Column("file_path", sa.String(1000), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("router_name", sa.String(150), nullable=False),
        sa.Column("auth_required", sa.Boolean(), nullable=False),
        sa.Column("dependencies_json", sa.JSON(), nullable=False),
        sa.Column("service_calls_json", sa.JSON(), nullable=False),
        sa.Column("model_accesses_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "code_database_models",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("table_name", sa.String(255), nullable=False),
        sa.Column("orm_framework", sa.String(80), nullable=False),
        sa.Column("file_path", sa.String(1000), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("fields_json", sa.JSON(), nullable=False),
        sa.Column("relationships_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "code_relationships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_type", sa.String(60), nullable=False),
        sa.Column("source_name", sa.String(300), nullable=False),
        sa.Column("source_file", sa.String(1000), nullable=False),
        sa.Column("target_type", sa.String(60), nullable=False),
        sa.Column("target_name", sa.String(300), nullable=False),
        sa.Column("target_file", sa.String(1000), nullable=False),
        sa.Column("relationship_type", sa.String(60), nullable=False),
        sa.Column("verification_status", sa.String(30), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "commit_relationships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_commit_hash", sa.String(64), nullable=False),
        sa.Column("target_commit_hash", sa.String(64), nullable=False),
        sa.Column("relationship_type", sa.String(40), nullable=False),
        sa.Column("shared_files_json", sa.JSON(), nullable=False),
        sa.Column("shared_signals_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(20), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "evolution_stages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repository_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("technical_implications", sa.Text(), nullable=False),
        sa.Column("motivation_type", sa.String(30), nullable=False),
        sa.Column("motivation", sa.Text(), nullable=False),
        sa.Column("supporting_commits_json", sa.JSON(), nullable=False),
        sa.Column("relevant_files_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in [
        "evolution_stages",
        "commit_relationships",
        "code_relationships",
        "code_database_models",
        "code_endpoints",
        "code_chunks",
        "repository_files",
    ]:
        op.drop_table(table)
