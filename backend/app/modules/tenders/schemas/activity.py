"""招标长任务活动流与项目对话 HTTP 契约。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.tenders.activity.models import (
    TenderEventType,
    TenderMessageRole,
    TenderMessageStatus,
)


class TenderTaskEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    task_id: UUID | None
    sequence: int
    event_type: TenderEventType
    stage: str
    progress: int
    title: str
    detail: str | None
    page_number: int | None
    item_count: int | None
    created_at: datetime


class TenderTaskEventPage(BaseModel):
    items: tuple[TenderTaskEventResponse, ...]
    next_sequence: int


class TenderMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20_000)


class TenderMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    task_id: UUID | None
    created_by_user_id: UUID | None
    role: TenderMessageRole
    status: TenderMessageStatus
    content: str
    created_at: datetime


__all__ = [
    "TenderMessageCreate",
    "TenderMessageResponse",
    "TenderTaskEventPage",
    "TenderTaskEventResponse",
]
