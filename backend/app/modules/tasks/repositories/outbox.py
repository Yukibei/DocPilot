"""任务 Outbox 的入队、补偿与发布状态仓储。"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tasks.models import Task, TaskOutbox
from app.modules.tasks.payloads import TaskPayloadRecord
from app.modules.tasks.states import OutboxStatus, TaskStatus


class TaskOutboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def enqueue(
        self,
        task_id: UUID,
        payload: TaskPayloadRecord,
        available_at: datetime | None = None,
    ) -> None:
        statement = insert(TaskOutbox).values(
            task_id=task_id,
            event_type="task.queued",
            payload=payload,
            status=OutboxStatus.PENDING.value,
            attempts=0,
            available_at=available_at or datetime.now(UTC),
        )
        await self._session.execute(
            statement.on_conflict_do_nothing(
                index_elements=[TaskOutbox.task_id],
                index_where=TaskOutbox.status == OutboxStatus.PENDING,
            )
        )

    async def enqueue_available(self) -> int:
        now = datetime.now(UTC)
        source = select(
            Task.id,
            literal("task.queued"),
            Task.payload,
            literal(OutboxStatus.PENDING.value),
            literal(0),
            literal(now),
        ).where(Task.status == TaskStatus.QUEUED, Task.available_at <= now)
        statement = insert(TaskOutbox).from_select(
            ["task_id", "event_type", "payload", "status", "attempts", "available_at"],
            source,
        )
        result = await self._session.execute(
            statement.on_conflict_do_nothing(
                index_elements=[TaskOutbox.task_id],
                index_where=TaskOutbox.status == OutboxStatus.PENDING,
            )
        )
        return int(result.rowcount or 0)

    async def pending(self, limit: int = 100) -> list[TaskOutbox]:
        rows = await self._session.scalars(
            select(TaskOutbox)
            .where(
                TaskOutbox.status == OutboxStatus.PENDING,
                TaskOutbox.available_at <= datetime.now(UTC),
            )
            .order_by(TaskOutbox.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(rows)

    async def mark_published(self, outbox: TaskOutbox) -> None:
        outbox.status = OutboxStatus.PUBLISHED
        outbox.published_at = datetime.now(UTC)
        outbox.attempts += 1


__all__ = ["TaskOutboxRepository"]
