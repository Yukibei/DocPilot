"""章节、强制条款与项目事实 ORM 模型。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, CreatedAtMixin, UpdatedAtMixin, UUIDPrimaryKeyMixin
from app.modules.tenders.domain.models import ClauseCategory, ReviewStatus, RiskLevel


class TenderChapter(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "tender_chapters"
    __table_args__ = (
        Index("uq_tender_chapters_number", "project_id", "chapter_number", unique=True),
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tender_projects.id", ondelete="CASCADE")
    )
    chapter_number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(30))
    start_page: Mapped[int] = mapped_column(Integer)
    end_page: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[float] = mapped_column(Float)
    evidence: Mapped[list[str]] = mapped_column(JSONB)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TenderClause(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "tender_clauses"
    __table_args__ = (
        CheckConstraint(
            "category IN ('qualification_hard','material_required','scoring_condition',"
            "'performance_obligation','exception_or_terminology','other_mandatory')",
            name="tender_clauses_category",
        ),
        CheckConstraint(
            "risk_level IN ('critical','high','medium','low','info')",
            name="tender_clauses_risk",
        ),
        CheckConstraint(
            "review_status IN ('pending','confirmed','rejected','edited')",
            name="tender_clauses_review_status",
        ),
        Index("uq_tender_clauses_clause_id", "project_id", "clause_id", unique=True),
        Index("ix_tender_clauses_review", "project_id", "review_status", "risk_level"),
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tender_projects.id", ondelete="CASCADE")
    )
    clause_id: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    category: Mapped[ClauseCategory] = mapped_column(String(40))
    risk_level: Mapped[RiskLevel] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(500))
    confidence: Mapped[float] = mapped_column(Float)
    page_number: Mapped[int] = mapped_column(Integer)
    start_offset: Mapped[int] = mapped_column(Integer)
    end_offset: Mapped[int] = mapped_column(Integer)
    keyword: Mapped[str] = mapped_column(String(30))
    evidence_context: Mapped[str] = mapped_column(Text)
    review_status: Mapped[ReviewStatus] = mapped_column(
        String(20), default=ReviewStatus.PENDING, server_default="pending"
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TenderFactRecord(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "tender_facts"
    __table_args__ = (
        Index("uq_tender_facts_key", "project_id", "fact_key", unique=True),
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tender_projects.id", ondelete="CASCADE")
    )
    fact_key: Mapped[str] = mapped_column(String(100))
    label: Mapped[str] = mapped_column(String(100))
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    placeholder: Mapped[str | None] = mapped_column(String(300), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TenderReviewEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "tender_review_events"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('chapter','clause','fact')",
            name="tender_review_events_entity_type",
        ),
        Index("ix_tender_review_events_project", "project_id", "created_at"),
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tender_projects.id", ondelete="CASCADE")
    )
    entity_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(50))
    summary: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )


__all__ = [
    "TenderChapter",
    "TenderClause",
    "TenderFactRecord",
    "TenderReviewEvent",
]
