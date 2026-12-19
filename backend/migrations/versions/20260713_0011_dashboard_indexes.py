"""增加工作台空间范围查询索引。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260713_0011"
down_revision: str | None = "20260713_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_document_versions_document_version_desc",
        "document_versions", ["document_id", sa.text("version_number DESC")],
    )
    op.create_index(
        "ix_tasks_dashboard_active", "tasks",
        ["organization_id", "space_id", sa.text("created_at DESC")],
        postgresql_where=sa.text("status IN ('queued','claimed','running')"),
    )


def downgrade() -> None:
    op.drop_index("ix_tasks_dashboard_active", table_name="tasks")
    op.drop_index(
        "ix_document_versions_document_version_desc", table_name="document_versions"
    )
