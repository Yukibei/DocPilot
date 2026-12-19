"""人工复核请求契约。"""
from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from app.modules.tenders.domain.models import ClauseCategory, ReviewStatus, RiskLevel


class ChapterReviewUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)
    confirmed: bool
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_range(self) -> ChapterReviewUpdate:
        if (
            self.start_page is not None
            and self.end_page is not None
            and self.end_page < self.start_page
        ):
            raise ValueError("章节结束页不能早于起始页")
        return self


class ClauseReviewUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1)
    category: ClauseCategory | None = None
    risk_level: RiskLevel | None = None
    review_status: ReviewStatus
    note: str | None = Field(default=None, max_length=2000)


class FactReviewUpdate(BaseModel):
    value: str | None = Field(default=None, max_length=5000)
    confirmed: bool
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_confirmed_value(self) -> FactReviewUpdate:
        if self.confirmed and not (self.value and self.value.strip()):
            raise ValueError("确认项目事实时必须填写值")
        return self


__all__ = ["ChapterReviewUpdate", "ClauseReviewUpdate", "FactReviewUpdate"]
