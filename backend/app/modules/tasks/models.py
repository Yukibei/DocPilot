"""持久任务 ORM 模型。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, CreatedAtMixin, UpdatedAtMixin, UUIDPrimaryKeyMixin
from app.modules.tasks.payloads import TaskPayloadRecord, TaskResultRecord
from app.modules.tasks.states import OutboxStatus, TaskErrorCode, TaskStage, TaskStatus


class Task(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "error_code IS NULL OR error_code IN "
            "('execution_failed','invalid_payload','storage_delete_failed','document_not_found')",
            name="ck_tasks_error_code",
        ),
        CheckConstraint(
            "execution_generation >= 0", name="ck_tasks_execution_generation"
        ),
    )
    organization_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    actor_user_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    space_id: Mapped[UUID | None] = mapped_column(PostgreSQLUUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE"), nullable=True)
    task_type: Mapped[str] = mapped_column(String(100))
    status: Mapped[TaskStatus] = mapped_column(String(20), default=TaskStatus.QUEUED, server_default=TaskStatus.QUEUED.value)
    stage: Mapped[TaskStage] = mapped_column(String(100), default=TaskStage.QUEUED, server_default=TaskStage.QUEUED.value)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    execution_generation: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    payload: Mapped[TaskPayloadRecord] = mapped_column(JSONB)
    result: Mapped[TaskResultRecord | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[TaskErrorCode | None] = mapped_column(String(50), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaskOutbox(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "task_outbox"
    __table_args__ = (Index("uq_task_outbox_pending_task", "task_id", unique=True, postgresql_where=text("status='pending'")),)
    task_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(150))
    payload: Mapped[TaskPayloadRecord] = mapped_column(JSONB)
    status: Mapped[OutboxStatus] = mapped_column(String(20), default=OutboxStatus.PENDING, server_default=OutboxStatus.PENDING.value)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


__all__ = ["Task", "TaskOutbox"]
