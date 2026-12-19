"""章节、条款与项目事实人工复核编排。"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status

from app.modules.tenders.domain.models import ReviewStatus
from app.modules.tenders.persistence.analysis_models import (
    TenderChapter,
    TenderClause,
    TenderFactRecord,
)
from app.modules.tenders.persistence.project_repository import TenderProjectRepository
from app.modules.tenders.persistence.review_repository import TenderReviewRepository
from app.modules.tenders.schemas.reviews import (
    ChapterReviewUpdate,
    ClauseReviewUpdate,
    FactReviewUpdate,
)


class TenderReviewWorkflow:
    def __init__(
        self,
        projects: TenderProjectRepository,
        reviews: TenderReviewRepository,
    ) -> None:
        self._projects = projects
        self._reviews = reviews

    async def _project(
        self, organization_id: UUID, space_id: UUID, project_id: UUID
    ):
        project = await self._projects.visible_project(
            organization_id, space_id, project_id
        )
        if project is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "招标处理项目不存在")
        return project

    async def chapter(
        self,
        organization_id: UUID,
        space_id: UUID,
        project_id: UUID,
        entity_id: UUID,
        actor_id: UUID,
        update: ChapterReviewUpdate,
    ) -> TenderChapter:
        project = await self._project(organization_id, space_id, project_id)
        chapter = await self._reviews.chapter(project_id, entity_id)
        if chapter is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "章节不存在")
        start = update.start_page or chapter.start_page
        end = update.end_page or chapter.end_page
        if end < start or project.page_count is None or end > project.page_count:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "章节页码范围无效")
        chapter.title = update.title or chapter.title
        chapter.start_page = start
        chapter.end_page = end
        chapter.confirmed = update.confirmed
        chapter.review_note = update.note
        chapter.reviewed_by_user_id = actor_id
        chapter.reviewed_at = datetime.now(UTC)
        await self._reviews.event(
            project_id=project_id, entity_type="chapter", entity_id=chapter.id,
            action="confirmed" if update.confirmed else "unconfirmed",
            summary=f"第{chapter.chapter_number}章范围更新为{start}-{end}页",
            note=update.note, actor_user_id=actor_id,
        )
        await self._projects.commit()
        return chapter

    async def clause(
        self,
        organization_id: UUID,
        space_id: UUID,
        project_id: UUID,
        entity_id: UUID,
        actor_id: UUID,
        update: ClauseReviewUpdate,
    ) -> TenderClause:
        await self._project(organization_id, space_id, project_id)
        clause = await self._reviews.clause(project_id, entity_id)
        if clause is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "条款不存在")
        edited = update.text is not None and update.text != clause.text
        if update.text is not None:
            clause.text = update.text
        if update.category is not None:
            clause.category = update.category
        if update.risk_level is not None:
            clause.risk_level = update.risk_level
        clause.review_status = ReviewStatus.EDITED if edited else update.review_status
        clause.review_note = update.note
        clause.reviewed_by_user_id = actor_id
        clause.reviewed_at = datetime.now(UTC)
        await self._reviews.event(
            project_id=project_id, entity_type="clause", entity_id=clause.id,
            action=clause.review_status.value,
            summary=f"条款分类={clause.category}，风险={clause.risk_level}",
            note=update.note, actor_user_id=actor_id,
        )
        await self._projects.commit()
        return clause

    async def fact(
        self,
        organization_id: UUID,
        space_id: UUID,
        project_id: UUID,
        entity_id: UUID,
        actor_id: UUID,
        update: FactReviewUpdate,
    ) -> TenderFactRecord:
        await self._project(organization_id, space_id, project_id)
        fact = await self._reviews.fact(project_id, entity_id)
        if fact is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "项目事实不存在")
        fact.value = update.value.strip() if update.value else None
        fact.confirmed = update.confirmed
        fact.review_note = update.note
        fact.reviewed_by_user_id = actor_id
        fact.reviewed_at = datetime.now(UTC)
        await self._reviews.event(
            project_id=project_id, entity_type="fact", entity_id=fact.id,
            action="confirmed" if update.confirmed else "unconfirmed",
            summary=f"项目事实“{fact.label}”已{'确认' if update.confirmed else '取消确认'}",
            note=update.note, actor_user_id=actor_id,
        )
        await self._projects.commit()
        return fact


__all__ = ["TenderReviewWorkflow"]
