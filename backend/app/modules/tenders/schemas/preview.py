"""招标演示预览 HTTP 契约。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.tenders.preview.models import PreviewDocumentKind, PreviewTaskStatus


class TenderPreviewDocumentResponse(BaseModel):
    kind: PreviewDocumentKind
    filename: str
    download_url: str


class TenderPreviewTaskResponse(BaseModel):
    id: UUID
    title: str
    source_filename: str
    source_size_bytes: int = Field(ge=1)
    status: PreviewTaskStatus
    progress: int = Field(ge=0, le=100)
    stage: str
    elapsed_seconds: int = Field(ge=0)
    total_duration_seconds: int = Field(ge=1)
    next_release_seconds: int | None = Field(default=None, ge=0)
    release_schedule_seconds: tuple[int, ...] = ()
    created_at: datetime
    documents: tuple[TenderPreviewDocumentResponse, ...] = ()


__all__ = ["TenderPreviewDocumentResponse", "TenderPreviewTaskResponse"]
