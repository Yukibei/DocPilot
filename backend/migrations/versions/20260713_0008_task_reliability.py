"""修复任务默认状态并保证每个任务只有一个待发布 Outbox。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260713_0008"
down_revision: str | None = "20260713_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("tasks", "status", server_default="queued")
    op.execute(
        "DELETE FROM task_outbox older USING task_outbox newer "
        "WHERE older.task_id=newer.task_id AND older.status='pending' "
        "AND newer.status='pending' AND older.id<newer.id"
    )
    op.create_index(
        "uq_task_outbox_pending_task",
        "task_outbox",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text("status='pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_task_outbox_pending_task", table_name="task_outbox")
    op.alter_column("tasks", "status", server_default="pending")
