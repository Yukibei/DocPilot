"""招标分析结果人工复核写入。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tenders.persistence.analysis_models import (
    TenderChapter,
    TenderClause,
    TenderFactRecord,
    TenderReviewEvent,
)


class TenderReviewRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def chapter(self, project_id: UUID, entity_id: UUID) -> TenderChapter | None:
        return await self._session.scalar(select(TenderChapter).where(
            TenderChapter.id == entity_id,
            TenderChapter.project_id == project_id,
        ).with_for_update())

    async def clause(self, project_id: UUID, entity_id: UUID) -> TenderClause | None:
        return await self._session.scalar(select(TenderClause).where(
            TenderClause.id == entity_id,
            TenderClause.project_id == project_id,
        ).with_for_update())

    async def fact(self, project_id: UUID, entity_id: UUID) -> TenderFactRecord | None:
        return await self._session.scalar(select(TenderFactRecord).where(
            TenderFactRecord.id == entity_id,
            TenderFactRecord.project_id == project_id,
        ).with_for_update())

    async def event(
        self,
        *,
        project_id: UUID,
        entity_type: str,
        entity_id: UUID,
        action: str,
        summary: str,
        note: str | None,
        actor_user_id: UUID,
    ) -> None:
        self._session.add(TenderReviewEvent(
            project_id=project_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            summary=summary,
            note=note,
            actor_user_id=actor_user_id,
        ))
        await self._session.flush()


__all__ = ["TenderReviewRepository"]
