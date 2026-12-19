"""持久任务 API 契约。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.tasks.payloads import PublicTaskPayload, TaskResult
from app.modules.tasks.states import TaskErrorCode, TaskStatus


class TaskCreate(BaseModel):
    payload: PublicTaskPayload
    space_id: UUID | None = None
    max_retries: int = Field(3, ge=0, le=20)


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization_id: UUID
    actor_user_id: UUID | None
    space_id: UUID | None
    task_type: str
    status: TaskStatus
    stage: str
    progress: int
    retry_count: int
    max_retries: int
    error_message: str | None
    error_code: TaskErrorCode | None
    result: TaskResult | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class TaskListItem(TaskResponse):
    actor_display_name: str | None
    can_cancel: bool


class TaskListResponse(BaseModel):
    items: list[TaskListItem]
    total: int
    page: int
    page_size: int


__all__ = [
    "TaskCreate", "TaskListItem", "TaskListResponse", "TaskResponse", "TaskStatus"
]
