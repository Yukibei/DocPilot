"""招标项目活动和对话的持久化模型。"""
from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class TenderEventType(StrEnum):
    STATUS = "status"
    PROGRESS = "progress"
    ASSISTANT = "assistant"
    ARTIFACT = "artifact"
    WARNING = "warning"
    ERROR = "error"


class TenderMessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class TenderMessageStatus(StrEnum):
    COMPLETED = "completed"
    STREAMING = "streaming"
    FAILED = "failed"


class TenderTaskEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "tender_task_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('status','progress','assistant','artifact','warning','error')",
            name="tender_task_events_type",
        ),
        CheckConstraint("progress BETWEEN 0 AND 100", name="tender_task_events_progress"),
        CheckConstraint(
            "page_number IS NULL OR page_number >= 1",
            name="tender_task_events_page_number",
        ),
        Index("ix_tender_task_events_project_sequence", "project_id", "sequence"),
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tender_projects.id", ondelete="CASCADE")
    )
    task_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    sequence: Mapped[int] = mapped_column(
        BigInteger, Identity(start=1), nullable=False, unique=True
    )
    event_type: Mapped[TenderEventType] = mapped_column(String(30))
    stage: Mapped[str] = mapped_column(String(100))
    progress: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item_count: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TenderProjectMessage(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "tender_messages"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user','assistant','system')", name="tender_messages_role"
        ),
        CheckConstraint(
            "status IN ('completed','streaming','failed')",
            name="tender_messages_status",
        ),
        Index("ix_tender_messages_project_created", "project_id", "created_at"),
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tender_projects.id", ondelete="CASCADE")
    )
    task_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    role: Mapped[TenderMessageRole] = mapped_column(String(20))
    status: Mapped[TenderMessageStatus] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)


__all__ = [
    "TenderEventType",
    "TenderMessageRole",
    "TenderMessageStatus",
    "TenderProjectMessage",
    "TenderTaskEvent",
]
