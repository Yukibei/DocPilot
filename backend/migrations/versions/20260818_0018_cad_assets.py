"""建立 CAD 文档、分析版本与产物事实表。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20260818_0018"
down_revision: str | None = "20260817_0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cad_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("space_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("original_filename", sa.String(500), nullable=False),
        sa.Column("content_type", sa.String(255), nullable=False),
        sa.Column("source_storage_key", sa.String(1024), nullable=False, unique=True),
        sa.Column("source_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("source_version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("current_analysis_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="processing"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("source_size_bytes >= 0", name="ck_cad_documents_source_size"),
        sa.CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="ck_cad_documents_sha256"),
        sa.CheckConstraint("source_version_number >= 1", name="ck_cad_documents_source_version"),
        sa.CheckConstraint("current_analysis_version >= 1", name="ck_cad_documents_analysis_version"),
        sa.CheckConstraint("status IN ('processing','ready','failed')", name="ck_cad_documents_status"),
    )
    op.create_index(
        "ix_cad_documents_space_created", "cad_documents",
        ["organization_id", "space_id", "created_at"],
    )
    op.create_table(
        "cad_analysis_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("document_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("cad_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="processing"),
        sa.Column("schema_version", sa.String(30), nullable=True),
        sa.Column("parser_version", sa.String(80), nullable=True),
        sa.Column("report_storage_key", sa.String(1024), nullable=True, unique=True),
        sa.Column("drawing_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("title_field_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("axis_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("axis_group_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("member_candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("member_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dimension_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("weld_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("material_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_required_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("version_number >= 1", name="ck_cad_analysis_runs_version"),
        sa.CheckConstraint("status IN ('processing','ready','failed')", name="ck_cad_analysis_runs_status"),
        sa.UniqueConstraint("document_id", "version_number", name="uq_cad_analysis_runs_version"),
    )
    op.create_index("ix_cad_analysis_runs_document", "cad_analysis_runs", ["document_id", "created_at"])
    op.create_table(
        "cad_artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("analysis_run_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("cad_analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("artifact_type", sa.String(40), nullable=False),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("content_type", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(1024), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("artifact_type IN ('structured_report','member_inventory','member_annotations','axis_annotations')",
                           name="ck_cad_artifacts_type"),
        sa.CheckConstraint("size_bytes >= 0", name="ck_cad_artifacts_size"),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_cad_artifacts_sha256"),
        sa.UniqueConstraint("analysis_run_id", "artifact_type", name="uq_cad_artifacts_run_type"),
    )
    op.create_index("ix_cad_artifacts_run", "cad_artifacts", ["analysis_run_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_cad_artifacts_run", table_name="cad_artifacts")
    op.drop_table("cad_artifacts")
    op.drop_index("ix_cad_analysis_runs_document", table_name="cad_analysis_runs")
    op.drop_table("cad_analysis_runs")
    op.drop_index("ix_cad_documents_space_created", table_name="cad_documents")
    op.drop_table("cad_documents")
