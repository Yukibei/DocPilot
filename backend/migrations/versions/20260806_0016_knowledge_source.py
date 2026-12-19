"""建立知识源版本和可追溯知识切片表。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20260806_0016"
down_revision: str | None = "20260803_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _uuid_column() -> sa.Column[object]:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def _created_at_column() -> sa.Column[object]:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def upgrade() -> None:
    op.create_table(
        "knowledge_sources",
        _uuid_column(),
        sa.Column("source_filename", sa.String(512), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("chunk_snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("tagged_snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        _created_at_column(),
        sa.CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_sources_source_sha256",
        ),
        sa.CheckConstraint(
            "chunk_snapshot_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_sources_chunk_snapshot_sha256",
        ),
        sa.CheckConstraint(
            "tagged_snapshot_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_sources_tagged_snapshot_sha256",
        ),
        sa.CheckConstraint(
            "chunk_count >= 0",
            name="ck_knowledge_sources_chunk_count",
        ),
        sa.CheckConstraint(
            "status IN ('building', 'ready', 'failed')",
            name="ck_knowledge_sources_status",
        ),
    )

    op.create_table(
        "knowledge_chunks",
        sa.Column("chunk_id", sa.String(64), primary_key=True),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("block_type", sa.String(32), nullable=False),
        sa.Column("content_role", sa.String(32), nullable=False),
        sa.Column("reuse_policy", sa.String(32), nullable=False),
        sa.Column("requirement_kind", sa.String(20), nullable=False),
        sa.Column("section_path", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("locator", sa.String(160), nullable=False),
        sa.Column("element_start_index", sa.Integer(), nullable=False),
        sa.Column("element_end_index", sa.Integer(), nullable=False),
        sa.Column("paragraph_start", sa.Integer(), nullable=True),
        sa.Column("paragraph_end", sa.Integer(), nullable=True),
        sa.Column("table_index", sa.Integer(), nullable=True),
        sa.Column("header_row_index", sa.Integer(), nullable=True),
        sa.Column("row_start", sa.Integer(), nullable=True),
        sa.Column("row_end", sa.Integer(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("is_navigation", sa.Boolean(), nullable=False),
        sa.Column("is_oversized", sa.Boolean(), nullable=False),
        _created_at_column(),
        sa.CheckConstraint(
            "chunk_id ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_chunks_chunk_id",
        ),
        sa.CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_chunks_source_sha256",
        ),
        sa.CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_chunks_content_hash",
        ),
        sa.CheckConstraint(
            "element_end_index >= element_start_index",
            name="ck_knowledge_chunks_element_range",
        ),
        sa.CheckConstraint(
            "paragraph_end IS NULL OR paragraph_start IS NOT NULL",
            name="ck_knowledge_chunks_paragraph_pair",
        ),
        sa.CheckConstraint(
            "row_end IS NULL OR row_start IS NOT NULL",
            name="ck_knowledge_chunks_row_pair",
        ),
        sa.CheckConstraint(
            "block_type IN ('paragraph', 'navigation', 'table_rows')",
            name="ck_knowledge_chunks_block_type",
        ),
        sa.CheckConstraint(
            "content_role IN ('structure_only', 'project_fact', 'requirement', 'resource', 'credential', 'method')",
            name="ck_knowledge_chunks_content_role",
        ),
        sa.CheckConstraint(
            "reuse_policy IN ('structure_only', 'same_project_only', 'quote_required', 'resource_commitment', 'credential_evidence', 'adaptable_method')",
            name="ck_knowledge_chunks_reuse_policy",
        ),
        sa.CheckConstraint(
            "requirement_kind IN ('mandatory', 'prohibited', 'descriptive')",
            name="ck_knowledge_chunks_requirement_kind",
        ),
        sa.UniqueConstraint("source_id", "chunk_id", name="uq_knowledge_chunks_source_chunk"),
    )

    op.create_index(
        "ix_knowledge_chunks_source_policy",
        "knowledge_chunks",
        ["source_id", "reuse_policy"],
    )
    op.create_index(
        "ix_knowledge_chunks_source_role",
        "knowledge_chunks",
        ["source_id", "content_role"],
    )
    op.create_index(
        "ix_knowledge_chunks_section_path",
        "knowledge_chunks",
        ["section_path"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_knowledge_chunks_section_path", table_name="knowledge_chunks")
    op.drop_index("ix_knowledge_chunks_source_role", table_name="knowledge_chunks")
    op.drop_index("ix_knowledge_chunks_source_policy", table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_sources")
