"""建立知识媒体事实表。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20260817_0017"
down_revision: str | None = "20260806_0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "knowledge_media",
        sa.Column("media_id", sa.String(64), primary_key=True),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("element_index", sa.Integer(), nullable=False),
        sa.Column("section_path", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("locator", sa.String(160), nullable=False),
        sa.Column("relationship_id", sa.String(64), nullable=False),
        sa.Column("relationship_type", sa.Text(), nullable=False),
        sa.Column("target_name", sa.String(512), nullable=False),
        sa.Column("media_kind", sa.String(32), nullable=False),
        sa.Column("content_type", sa.String(160), nullable=True),
        sa.Column("object_key", sa.String(1024), nullable=True),
        sa.Column("content_sha256", sa.String(64), nullable=True),
        sa.Column("byte_size", sa.BigInteger(), nullable=True),
        sa.Column("context_text", sa.Text(), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column("index_text", sa.Text(), nullable=False),
        sa.Column("ocr_confidence", sa.Float(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "media_id ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_media_media_id",
        ),
        sa.CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_media_source_sha256",
        ),
        sa.CheckConstraint(
            "content_sha256 IS NULL OR content_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_media_content_sha256",
        ),
        sa.CheckConstraint(
            "element_index >= 0",
            name="ck_knowledge_media_element_index",
        ),
        sa.CheckConstraint(
            "byte_size IS NULL OR byte_size >= 0",
            name="ck_knowledge_media_byte_size",
        ),
        sa.CheckConstraint(
            "ocr_confidence IS NULL OR (ocr_confidence >= 0 AND ocr_confidence <= 1)",
            name="ck_knowledge_media_ocr_confidence",
        ),
        sa.CheckConstraint(
            "media_kind IN ('image', 'embedded_object', 'chart', 'external_media')",
            name="ck_knowledge_media_kind",
        ),
        sa.CheckConstraint(
            "status IN ('ready', 'unsupported', 'failed')",
            name="ck_knowledge_media_status",
        ),
        sa.UniqueConstraint(
            "source_id",
            "element_index",
            "relationship_id",
            name="uq_knowledge_media_source_location",
        ),
    )
    op.create_index(
        "ix_knowledge_media_source_kind",
        "knowledge_media",
        ["source_id", "media_kind"],
    )
    op.create_index(
        "ix_knowledge_media_section_path",
        "knowledge_media",
        ["section_path"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_knowledge_media_section_path", table_name="knowledge_media")
    op.drop_index("ix_knowledge_media_source_kind", table_name="knowledge_media")
    op.drop_table("knowledge_media")
