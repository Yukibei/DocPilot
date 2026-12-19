"""招标处理项目请求与响应。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.tenders.domain.status import TenderProjectStatus


class TenderProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    space_id: UUID
    created_by_user_id: UUID
    last_task_id: UUID | None
    title: str
    original_filename: str
    content_type: str
    source_size_bytes: int
    source_sha256: str
    status: TenderProjectStatus
    progress: int
    analysis_revision: int
    page_count: int | None
    schema_version: str | None
    analyzer_version: str | None
    rule_version: str | None
    model_version: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class TenderProjectListResponse(BaseModel):
    items: list[TenderProjectResponse]
    total: int
    page: int
    page_size: int


__all__ = ["TenderProjectListResponse", "TenderProjectResponse"]
