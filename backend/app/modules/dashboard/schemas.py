"""企业工作台汇总的强类型契约。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.modules.spaces.models import SpaceKind, SpaceRole
from app.modules.tasks.states import TaskStage, TaskStatus


class RecentDocument(BaseModel):
    document_id: UUID
    space_id: UUID
    title: str
    version_number: int
    modified_by_user_id: UUID | None
    modified_at: datetime


class PendingApproval(BaseModel):
    approval_id: UUID
    document_id: UUID
    document_title: str
    version_number: int
    submitted_by_user_id: UUID
    submitted_by_display_name: str
    submitted_at: datetime


class EditingTask(BaseModel):
    task_id: UUID
    space_id: UUID
    task_type: str
    status: TaskStatus
    stage: TaskStage
    progress: int


class FavoriteSpace(BaseModel):
    space_id: UUID
    name: str
    kind: SpaceKind
    role: SpaceRole


class Notification(BaseModel):
    notification_id: UUID
    title: str
    created_at: datetime


class DashboardSummary(BaseModel):
    recent_documents: list[RecentDocument]
    pending_approvals: list[PendingApproval]
    editing_tasks: list[EditingTask]
    favorite_spaces: list[FavoriteSpace]
    notifications: list[Notification]


__all__ = ["DashboardSummary"]
