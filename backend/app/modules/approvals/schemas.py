"""审批 HTTP API 的强类型契约。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.approvals.models import ApprovalStatus


class ApprovalCreate(BaseModel):
    space_id: UUID
    document_id: UUID
    document_version_id: UUID


class ApprovalDecision(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)


class ApprovalResponse(BaseModel):
    id: UUID
    organization_id: UUID
    space_id: UUID
    document_id: UUID
    document_version_id: UUID
    document_title: str
    version_number: int
    submitted_by_user_id: UUID
    submitted_by_display_name: str
    reviewed_by_user_id: UUID | None
    status: ApprovalStatus
    comment: str | None
    submitted_at: datetime
    decided_at: datetime | None


class ApprovalListResponse(BaseModel):
    items: list[ApprovalResponse]
    total: int
    page: int
    page_size: int


__all__ = [
    "ApprovalCreate", "ApprovalDecision", "ApprovalListResponse", "ApprovalResponse"
]
