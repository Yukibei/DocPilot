"""招标分析结果只读查询。"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tenders.domain.models import ReviewStatus, RiskLevel
from app.modules.tenders.persistence.analysis_models import (
    TenderChapter,
    TenderClause,
    TenderFactRecord,
)


@dataclass(frozen=True, slots=True)
class ClausePage:
    items: list[TenderClause]
    total: int


class TenderQueryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def chapters(self, project_id: UUID) -> list[TenderChapter]:
        result = await self._session.scalars(
            select(TenderChapter).where(
                TenderChapter.project_id == project_id
            ).order_by(TenderChapter.chapter_number)
        )
        return list(result)

    async def clauses(
        self,
        project_id: UUID,
        review_status: ReviewStatus | None,
        risk_level: RiskLevel | None,
        page: int,
        page_size: int,
    ) -> ClausePage:
        filters = [TenderClause.project_id == project_id]
        if review_status is not None:
            filters.append(TenderClause.review_status == review_status)
        if risk_level is not None:
            filters.append(TenderClause.risk_level == risk_level)
        total = await self._session.scalar(
            select(func.count()).select_from(TenderClause).where(*filters)
        )
        result = await self._session.scalars(
            select(TenderClause).where(*filters)
            .order_by(TenderClause.page_number, TenderClause.start_offset)
            .offset((page - 1) * page_size).limit(page_size)
        )
        return ClausePage(list(result), int(total or 0))

    async def facts(self, project_id: UUID) -> list[TenderFactRecord]:
        result = await self._session.scalars(
            select(TenderFactRecord).where(
                TenderFactRecord.project_id == project_id
            ).order_by(TenderFactRecord.created_at, TenderFactRecord.fact_key)
        )
        return list(result)


__all__ = ["ClausePage", "TenderQueryRepository"]
