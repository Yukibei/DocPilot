"""任务提交、查询、取消与 Outbox 分发。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.queue.port import TaskQueue
from app.modules.tasks.models import Task
from app.modules.tasks.payloads import DocumentMetadataProbePayload, TaskPayload
from app.modules.tasks.repositories.outbox import TaskOutboxRepository
from app.modules.tasks.repositories.query import TaskQueryRepository
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tasks.schemas import TaskListItem, TaskListResponse, TaskResponse
from app.modules.tasks.states import TaskStatus


class TaskService:
    def __init__(
        self, repository: TaskRepository, query_repository: TaskQueryRepository
    ) -> None:
        self._repository = repository
        self._queries = query_repository

    async def submit(self, organization_id: UUID, actor_id: UUID, space_id: UUID | None, payload: TaskPayload, max_retries: int) -> Task:
        document_id = payload.document_id if isinstance(payload, DocumentMetadataProbePayload) else None
        visible, permitted = await self._queries.validate_submission(
            organization_id, actor_id, space_id, document_id
        )
        if not visible:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "空间或文档不存在")
        if not permitted:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")
        return await self._repository.create(organization_id, actor_id, space_id, payload, max_retries)

    async def get(self, organization_id: UUID, user_id: UUID, task_id: UUID) -> Task:
        task = await self._queries.tenant_task(organization_id, task_id)
        if task is None or not await self._queries.can_access_task(task, user_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
        return task

    async def list(
        self, organization_id: UUID, user_id: UUID, space_id: UUID | None,
        task_status: TaskStatus | None, page: int, page_size: int,
    ) -> TaskListResponse:
        result = await self._queries.list_visible(
            organization_id, user_id, space_id, task_status, page, page_size
        )
        return TaskListResponse(
            items=[TaskListItem(
                **TaskResponse.model_validate(record.task).model_dump(),
                actor_display_name=record.actor_display_name,
                can_cancel=record.task.status in (
                    TaskStatus.QUEUED, TaskStatus.CLAIMED
                ),
            ) for record in result.items],
            total=result.total,
            page=page,
            page_size=page_size,
        )

    async def cancel(self, organization_id: UUID, user_id: UUID, task_id: UUID) -> None:
        task = await self.get(organization_id, user_id, task_id)
        if not await self._repository.cancel(organization_id, task_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "任务当前不可取消")


async def dispatch_outbox(session: AsyncSession, queue: TaskQueue) -> int:
    repository = TaskOutboxRepository(session)
    items = await repository.pending()
    for item in items:
        await queue.publish(item.task_id)
        await repository.mark_published(item)
    await session.commit()
    return len(items)


__all__ = ["TaskService", "dispatch_outbox"]
