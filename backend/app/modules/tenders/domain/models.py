"""招标文件分析快照的强类型领域模型。"""
from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class TextExtractionMethod(StrEnum):
    PDF_TEXT = "pdf_text"
    OCR = "ocr"
    MANUAL = "manual"
    OCR_REQUIRED = "ocr_required"


class ChapterKind(StrEnum):
    EVALUATION = "evaluation"
    BID_TEMPLATE = "bid_template"
    OTHER = "other"


class ClauseCategory(StrEnum):
    QUALIFICATION_HARD = "qualification_hard"
    MATERIAL_REQUIRED = "material_required"
    SCORING_CONDITION = "scoring_condition"
    PERFORMANCE_OBLIGATION = "performance_obligation"
    EXCEPTION_OR_TERMINOLOGY = "exception_or_terminology"
    OTHER_MANDATORY = "other_mandatory"


class RiskLevel(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    EDITED = "edited"


class PageText(FrozenModel):
    page_number: int = Field(ge=1)
    text: str
    extraction_method: TextExtractionMethod = TextExtractionMethod.PDF_TEXT
    confidence: float = Field(1.0, ge=0, le=1)


class ChapterRange(FrozenModel):
    chapter_number: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=300)
    kind: ChapterKind = ChapterKind.OTHER
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    confidence: float = Field(ge=0, le=1)
    evidence: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_range(self) -> ChapterRange:
        if self.end_page < self.start_page:
            raise ValueError("章节结束页不能早于起始页")
        return self


class ClauseEvidence(FrozenModel):
    page_number: int = Field(ge=1)
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    keyword: str = Field(min_length=1, max_length=30)
    context: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_offsets(self) -> ClauseEvidence:
        if self.end_offset <= self.start_offset:
            raise ValueError("证据结束位置必须晚于起始位置")
        return self


class MandatoryClause(FrozenModel):
    clause_id: str = Field(pattern=r"^must_[0-9a-f]{16}$")
    text: str = Field(min_length=1)
    category: ClauseCategory
    risk_level: RiskLevel
    reason: str = Field(min_length=1, max_length=500)
    confidence: float = Field(ge=0, le=1)
    review_status: ReviewStatus = ReviewStatus.PENDING
    evidence: ClauseEvidence


class TenderFact(FrozenModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,99}$")
    label: str = Field(min_length=1, max_length=100)
    value: str | None = None
    source_page: int | None = Field(default=None, ge=1)
    source_text: str | None = None
    confidence: float = Field(0, ge=0, le=1)
    confirmed: bool = False
    placeholder: str | None = None

    @model_validator(mode="after")
    def validate_source(self) -> TenderFact:
        if self.confirmed and not self.value:
            raise ValueError("已确认事实必须包含值")
        if self.source_page is not None and not self.source_text:
            raise ValueError("来源页存在时必须保存来源原文")
        return self


class TenderFacts(FrozenModel):
    items: tuple[TenderFact, ...] = ()

    @model_validator(mode="after")
    def validate_unique_keys(self) -> TenderFacts:
        keys = tuple(item.key for item in self.items)
        if len(keys) != len(set(keys)):
            raise ValueError("项目事实键不能重复")
        return self

    def get(self, key: str) -> TenderFact | None:
        return next((item for item in self.items if item.key == key), None)

    def value_or_placeholder(self, key: str, label: str) -> str:
        fact = self.get(key)
        if fact is not None and fact.value:
            return fact.value
        if fact is not None and fact.placeholder:
            return fact.placeholder
        return f"【待填写：{label}】"


class AnalysisProvenance(FrozenModel):
    analyzer_version: str = Field(min_length=1, max_length=50)
    rule_version: str = Field(min_length=1, max_length=50)
    model_version: str | None = Field(default=None, max_length=100)


class TenderAnalysisSnapshot(FrozenModel):
    schema_version: Literal["1.0"] = "1.0"
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    page_count: int = Field(ge=1)
    pages: tuple[PageText, ...]
    chapters: tuple[ChapterRange, ...] = ()
    clauses: tuple[MandatoryClause, ...] = ()
    facts: TenderFacts = Field(default_factory=TenderFacts)
    provenance: AnalysisProvenance

    @model_validator(mode="after")
    def validate_snapshot(self) -> TenderAnalysisSnapshot:
        numbers = tuple(page.page_number for page in self.pages)
        if len(self.pages) != self.page_count:
            raise ValueError("页数与页面数据数量不一致")
        if numbers != tuple(range(1, self.page_count + 1)):
            raise ValueError("页面必须从 1 开始连续排列")
        if any(chapter.end_page > self.page_count for chapter in self.chapters):
            raise ValueError("章节范围超出文档页数")
        if any(clause.evidence.page_number > self.page_count for clause in self.clauses):
            raise ValueError("条款证据页超出文档页数")
        return self


__all__ = [
    "AnalysisProvenance",
    "ChapterKind",
    "ChapterRange",
    "ClauseCategory",
    "ClauseEvidence",
    "MandatoryClause",
    "PageText",
    "ReviewStatus",
    "RiskLevel",
    "TenderAnalysisSnapshot",
    "TenderFact",
    "TenderFacts",
    "TextExtractionMethod",
]
