"""持久任务、Outbox 与状态机仓储。"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tasks.models import Task
from app.modules.tasks.repositories.outbox import TaskOutboxRepository
from app.modules.tasks.payloads import (
    TaskPayload,
    TaskPayloadRecord, TaskResultRecord,
    serialize_payload,
)
from app.modules.tasks.states import OutboxStatus, TaskErrorCode, TaskStage, TaskStatus


@dataclass(frozen=True, slots=True)
class ClaimedTask:
    task_id: UUID
    generation: int
    organization_id: UUID
    payload: TaskPayloadRecord


class TaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._outbox = TaskOutboxRepository(session)

    async def create(
        self,
        organization_id: UUID,
        actor_id: UUID,
        space_id: UUID | None,
        payload: TaskPayload,
        max_retries: int,
    ) -> Task:
        serialized = serialize_payload(payload)
        task = Task(
            organization_id=organization_id,
            actor_user_id=actor_id,
            space_id=space_id,
            task_type=payload.kind,
            status=TaskStatus.QUEUED,
            stage=TaskStage.QUEUED,
            progress=0,
            retry_count=0,
            max_retries=max_retries,
            payload=serialized,
            available_at=datetime.now(UTC),
        )
        self._session.add(task)
        await self._session.flush()
        await self._outbox.enqueue(task.id, serialized)
        return task

    async def cancel(self, organization_id: UUID, task_id: UUID) -> bool:
        now = datetime.now(UTC)
        result = await self._session.execute(
            update(Task)
            .where(
                Task.id == task_id,
                Task.organization_id == organization_id,
                Task.status.in_((TaskStatus.QUEUED, TaskStatus.CLAIMED)),
            )
            .values(
                status=TaskStatus.CANCELLED,
                stage=TaskStage.CANCELLED,
                cancelled_at=now,
                finished_at=now,
            )
            .returning(Task.id)
        )
        return result.scalar_one_or_none() is not None

    async def claim(self, task_id: UUID) -> ClaimedTask | None:
        now = datetime.now(UTC)
        result = await self._session.execute(
            update(Task)
            .where(
                Task.id == task_id,
                Task.status == TaskStatus.QUEUED,
                Task.available_at <= now,
            )
            .values(
                status=TaskStatus.CLAIMED,
                stage=TaskStage.CLAIMED,
                claimed_at=now,
                heartbeat_at=now,
                execution_generation=Task.execution_generation + 1,
            )
            .returning(
                Task.id, Task.execution_generation, Task.organization_id, Task.payload
            )
        )
        row = result.one_or_none()
        if row is None:
            return None
        return ClaimedTask(row.id, row.execution_generation, row.organization_id, row.payload)

    async def mark_running(self, task: ClaimedTask) -> bool:
        now = datetime.now(UTC)
        result = await self._session.execute(
            update(Task)
            .where(
                Task.id == task.task_id,
                Task.execution_generation == task.generation,
                Task.status == TaskStatus.CLAIMED,
            )
            .values(
                status=TaskStatus.RUNNING,
                stage=TaskStage.RUNNING,
                started_at=now,
                heartbeat_at=now,
            )
        )
        return bool(result.rowcount)

    async def heartbeat(self, task_id: UUID, generation: int) -> bool:
        result = await self._session.execute(
            update(Task)
            .where(
                Task.id == task_id,
                Task.execution_generation == generation,
                Task.status == TaskStatus.RUNNING,
            )
            .values(heartbeat_at=datetime.now(UTC))
        )
        return bool(result.rowcount)

    async def report_progress(
        self, task: ClaimedTask, stage: str, progress: int
    ) -> bool:
        result = await self._session.execute(
            update(Task)
            .where(
                Task.id == task.task_id,
                Task.execution_generation == task.generation,
                Task.status == TaskStatus.RUNNING,
                Task.progress <= progress,
            )
            .values(
                stage=stage[:100],
                progress=max(0, min(progress, 99)),
                heartbeat_at=datetime.now(UTC),
            )
        )
        return bool(result.rowcount)

    async def succeeded(
        self, task: ClaimedTask, result_payload: TaskResultRecord
    ) -> bool:
        now = datetime.now(UTC)
        result = await self._session.execute(
            update(Task).where(
                Task.id == task.task_id,
                Task.execution_generation == task.generation,
                Task.status == TaskStatus.RUNNING,
            ).values(
                status=TaskStatus.SUCCEEDED, stage=TaskStage.COMPLETED,
                progress=100, result=result_payload, error_code=None,
                error_message=None, finished_at=now, heartbeat_at=now,
            )
        )
        return bool(result.rowcount)

    async def failed(
        self, task: ClaimedTask, message: str, error_code: TaskErrorCode
    ) -> bool:
        current = await self._session.scalar(select(Task).where(
            Task.id == task.task_id,
            Task.execution_generation == task.generation,
            Task.status == TaskStatus.RUNNING,
        ))
        if current is None:
            return False
        next_retry = current.retry_count + 1
        retrying = next_retry <= current.max_retries
        available_at = datetime.now(UTC) + timedelta(seconds=next_retry)
        result = await self._session.execute(update(Task).where(
            Task.id == task.task_id,
            Task.execution_generation == task.generation,
            Task.status == TaskStatus.RUNNING,
        ).values(
            retry_count=next_retry,
            status=TaskStatus.QUEUED if retrying else TaskStatus.FAILED,
            stage=TaskStage.RETRY if retrying else TaskStage.FAILED,
            available_at=available_at if retrying else current.available_at,
            finished_at=None if retrying else datetime.now(UTC),
            error_message=message[:2000], error_code=error_code,
        ))
        if not result.rowcount:
            return False
        if retrying:
            await self._outbox.enqueue(task.task_id, task.payload, available_at)
        return True

    async def recover_for_restart(self, stale_seconds: int = 300) -> int:
        now = datetime.now(UTC)
        cutoff = now - timedelta(seconds=stale_seconds)
        last_activity = func.coalesce(
            Task.heartbeat_at, Task.claimed_at, Task.started_at, Task.updated_at
        )
        result = await self._session.execute(
            update(Task)
            .where(
                Task.status.in_((TaskStatus.CLAIMED, TaskStatus.RUNNING)),
                last_activity < cutoff,
            )
            .values(
                status=TaskStatus.QUEUED,
                stage=TaskStage.RECOVERED,
                available_at=now,
                claimed_at=None,
                heartbeat_at=None,
            )
        )
        return int(result.rowcount or 0) + await self._outbox.enqueue_available()

    async def recover_stale(self, stale_seconds: int = 300) -> int:
        return await self.recover_for_restart(stale_seconds)


__all__ = ["ClaimedTask", "TaskRepository"]
