"""持久任务 HTTP API。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.tasks.repositories.query import TaskQueryRepository
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tasks.schemas import TaskCreate, TaskListResponse, TaskResponse
from app.modules.tasks.service import TaskService
from app.modules.tasks.states import TaskStatus

router = APIRouter(prefix="/tasks", tags=["tasks"])


def get_service(session: Annotated[AsyncSession, Depends(get_identity_session)]) -> TaskService:
    return TaskService(TaskRepository(session), TaskQueryRepository(session))


@router.post("", response_model=TaskResponse, status_code=201)
async def create_task(request: TaskCreate, user: Annotated[CurrentUser, Depends(get_current_user)], service: Annotated[TaskService, Depends(get_service)]):
    return await service.submit(user.organization_id, user.id, request.space_id, request.payload, request.max_retries)


@router.get("", response_model=TaskListResponse)
async def list_tasks(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[TaskService, Depends(get_service)],
    space_id: UUID | None = None,
    task_status: Annotated[TaskStatus | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> TaskListResponse:
    return await service.list(
        user.organization_id, user.id, space_id, task_status, page, page_size
    )


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(task_id: UUID, user: Annotated[CurrentUser, Depends(get_current_user)], service: Annotated[TaskService, Depends(get_service)]):
    return await service.get(user.organization_id, user.id, task_id)


@router.post("/{task_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_task(task_id: UUID, user: Annotated[CurrentUser, Depends(get_current_user)], service: Annotated[TaskService, Depends(get_service)]) -> Response:
    await service.cancel(user.organization_id, user.id, task_id)
    return Response(status_code=204)


__all__ = ["router"]
