"""增加不可变文档源文件元数据。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260713_0005"
down_revision: str | None = "20260713_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("document_versions", sa.Column("original_filename", sa.String(500), nullable=True))
    op.add_column("document_versions", sa.Column("content_type", sa.String(255), nullable=True))
    op.add_column("document_versions", sa.Column("size_bytes", sa.BigInteger(), nullable=True))
    op.add_column("document_versions", sa.Column("sha256", sa.String(64), nullable=True))
    op.create_check_constraint("ck_document_versions_size_nonnegative", "document_versions", "size_bytes IS NULL OR size_bytes >= 0")


def downgrade() -> None:
    op.drop_constraint("ck_document_versions_size_nonnegative", "document_versions", type_="check")
    for column in ("sha256", "size_bytes", "content_type", "original_filename"):
        op.drop_column("document_versions", column)
