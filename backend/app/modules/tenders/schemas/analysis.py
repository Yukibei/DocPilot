"""章节、条款与项目事实查询响应。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.tenders.domain.models import ClauseCategory, ReviewStatus, RiskLevel


class TenderChapterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    chapter_number: int
    title: str
    kind: str
    start_page: int
    end_page: int
    confidence: float
    evidence: list[str]
    confirmed: bool
    review_note: str | None
    reviewed_by_user_id: UUID | None
    reviewed_at: datetime | None


class TenderClauseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    clause_id: str
    text: str
    category: ClauseCategory
    risk_level: RiskLevel
    reason: str
    confidence: float
    page_number: int
    start_offset: int
    end_offset: int
    keyword: str
    evidence_context: str
    review_status: ReviewStatus
    review_note: str | None
    reviewed_by_user_id: UUID | None
    reviewed_at: datetime | None


class TenderClauseListResponse(BaseModel):
    items: list[TenderClauseResponse]
    total: int
    page: int
    page_size: int


class TenderFactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    fact_key: str
    label: str
    value: str | None
    source_page: int | None
    source_text: str | None
    confidence: float
    confirmed: bool
    placeholder: str | None
    review_note: str | None
    reviewed_by_user_id: UUID | None
    reviewed_at: datetime | None


__all__ = [
    "TenderChapterResponse",
    "TenderClauseListResponse",
    "TenderClauseResponse",
    "TenderFactResponse",
]
