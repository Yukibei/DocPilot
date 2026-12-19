"""建立招标长任务活动流与项目对话。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260803_0015"
down_revision: str | None = "20260803_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _uuid() -> sa.Column[object]:
    return sa.Column(
        "id", postgresql.UUID(as_uuid=True), primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def _created_at() -> sa.Column[object]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False,
        server_default=sa.func.now(),
    )


def upgrade() -> None:
    op.create_table(
        "tender_task_events",
        _uuid(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tender_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sequence", sa.BigInteger(), sa.Identity(start=1), nullable=False, unique=True),
        sa.Column("event_type", sa.String(30), nullable=False),
        sa.Column("stage", sa.String(100), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("item_count", sa.Integer(), nullable=True),
        _created_at(),
        sa.CheckConstraint("event_type IN ('status','progress','assistant','artifact','warning','error')", name="ck_tender_task_events_type"),
        sa.CheckConstraint("progress BETWEEN 0 AND 100", name="ck_tender_task_events_progress"),
        sa.CheckConstraint("page_number IS NULL OR page_number >= 1", name="ck_tender_task_events_page_number"),
    )
    op.create_index(
        "ix_tender_task_events_project_sequence", "tender_task_events",
        ["project_id", "sequence"],
    )
    op.create_table(
        "tender_messages",
        _uuid(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tender_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        _created_at(),
        sa.CheckConstraint("role IN ('user','assistant','system')", name="ck_tender_messages_role"),
        sa.CheckConstraint("status IN ('completed','streaming','failed')", name="ck_tender_messages_status"),
    )
    op.create_index(
        "ix_tender_messages_project_created", "tender_messages",
        ["project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("tender_messages")
    op.drop_table("tender_task_events")
