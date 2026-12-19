"""增加持久任务稳定错误码。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260713_0009"
down_revision: str | None = "20260713_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("error_code", sa.String(50), nullable=True))
    op.create_check_constraint(
        "ck_tasks_error_code",
        "tasks",
        "error_code IS NULL OR error_code IN "
        "('execution_failed','invalid_payload','storage_delete_failed','document_not_found')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_tasks_error_code", "tasks", type_="check")
    op.drop_column("tasks", "error_code")
