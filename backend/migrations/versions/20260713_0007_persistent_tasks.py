"""扩展持久任务状态机与恢复字段。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260713_0007"
down_revision: str | None = "20260713_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_tasks_status", "tasks", type_="check")
    op.execute("UPDATE tasks SET status='queued' WHERE status='pending'")
    op.add_column("tasks", sa.Column("space_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("tasks", sa.Column("stage", sa.String(100), nullable=False, server_default="queued"))
    op.add_column("tasks", sa.Column("progress", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tasks", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tasks", sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("tasks", sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tasks", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tasks", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key("fk_tasks_space_id_spaces", "tasks", "spaces", ["space_id"], ["id"], ondelete="CASCADE")
    op.create_check_constraint("ck_tasks_status", "tasks", "status IN ('queued','claimed','running','succeeded','failed','cancelled')")
    op.create_check_constraint("ck_tasks_progress", "tasks", "progress BETWEEN 0 AND 100")
    op.create_check_constraint("ck_tasks_retries", "tasks", "retry_count >= 0 AND max_retries >= 0")
    op.execute("UPDATE tasks SET payload=jsonb_set(payload,'{kind}','\"storage.cleanup\"'::jsonb) WHERE task_type='storage.cleanup' AND NOT payload ? 'kind'")
    op.execute("UPDATE task_outbox SET payload=jsonb_set(payload,'{kind}','\"storage.cleanup\"'::jsonb) WHERE event_type='storage.cleanup.requested' AND NOT payload ? 'kind'")


def downgrade() -> None:
    op.drop_constraint("ck_tasks_retries", "tasks", type_="check")
    op.drop_constraint("ck_tasks_progress", "tasks", type_="check")
    op.drop_constraint("ck_tasks_status", "tasks", type_="check")
    op.drop_constraint("fk_tasks_space_id_spaces", "tasks", type_="foreignkey")
    for column in ("cancelled_at", "heartbeat_at", "claimed_at", "max_retries", "retry_count", "progress", "stage", "space_id"):
        op.drop_column("tasks", column)
    op.execute("UPDATE tasks SET status='pending' WHERE status IN ('queued','claimed')")
    op.execute("UPDATE tasks SET status='running' WHERE status='running'")
    op.create_check_constraint("ck_tasks_status", "tasks", "status IN ('pending','running','succeeded','failed','cancelled')")
