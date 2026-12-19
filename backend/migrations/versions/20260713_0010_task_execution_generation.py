"""增加任务执行代次栅栏。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260713_0010"
down_revision: str | None = "20260713_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column("execution_generation", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_tasks_execution_generation", "tasks", "execution_generation >= 0"
    )


def downgrade() -> None:
    op.drop_constraint("ck_tasks_execution_generation", "tasks", type_="check")
    op.drop_column("tasks", "execution_generation")
