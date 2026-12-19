"""章节、条款和事实查询与人工复核路由。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode
from app.modules.tenders.domain.models import ReviewStatus, RiskLevel
from app.modules.tenders.persistence.project_repository import TenderProjectRepository
from app.modules.tenders.persistence.query_repository import TenderQueryRepository
from app.modules.tenders.persistence.review_repository import TenderReviewRepository
from app.modules.tenders.routes.common import authorize, ensure_visible_project
from app.modules.tenders.schemas import (
    ChapterReviewUpdate,
    ClauseReviewUpdate,
    FactReviewUpdate,
    TenderChapterResponse,
    TenderClauseListResponse,
    TenderClauseResponse,
    TenderFactResponse,
)
from app.modules.tenders.workflows import TenderReviewWorkflow

router = APIRouter()


@router.get("/{project_id}/chapters", response_model=list[TenderChapterResponse])
async def list_chapters(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> list[TenderChapterResponse]:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    await ensure_visible_project(user.organization_id, space_id, project_id, session)
    items = await TenderQueryRepository(session).chapters(project_id)
    return [TenderChapterResponse.model_validate(item) for item in items]


@router.get("/{project_id}/clauses", response_model=TenderClauseListResponse)
async def list_clauses(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    review_status: ReviewStatus | None = None,
    risk_level: RiskLevel | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> TenderClauseListResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    await ensure_visible_project(user.organization_id, space_id, project_id, session)
    result = await TenderQueryRepository(session).clauses(
        project_id, review_status, risk_level, page, page_size
    )
    return TenderClauseListResponse(
        items=[TenderClauseResponse.model_validate(item) for item in result.items],
        total=result.total,
        page=page,
        page_size=page_size,
    )


@router.get("/{project_id}/facts", response_model=list[TenderFactResponse])
async def list_facts(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> list[TenderFactResponse]:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    await ensure_visible_project(user.organization_id, space_id, project_id, session)
    items = await TenderQueryRepository(session).facts(project_id)
    return [TenderFactResponse.model_validate(item) for item in items]


def _workflow(session: AsyncSession) -> TenderReviewWorkflow:
    return TenderReviewWorkflow(
        TenderProjectRepository(session), TenderReviewRepository(session)
    )


@router.patch("/{project_id}/chapters/{entity_id}", response_model=TenderChapterResponse)
async def review_chapter(
    space_id: UUID,
    project_id: UUID,
    entity_id: UUID,
    update: ChapterReviewUpdate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TenderChapterResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
    item = await _workflow(session).chapter(
        user.organization_id, space_id, project_id, entity_id, user.id, update
    )
    return TenderChapterResponse.model_validate(item)


@router.patch("/{project_id}/clauses/{entity_id}", response_model=TenderClauseResponse)
async def review_clause(
    space_id: UUID,
    project_id: UUID,
    entity_id: UUID,
    update: ClauseReviewUpdate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TenderClauseResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
    item = await _workflow(session).clause(
        user.organization_id, space_id, project_id, entity_id, user.id, update
    )
    return TenderClauseResponse.model_validate(item)


@router.patch("/{project_id}/facts/{entity_id}", response_model=TenderFactResponse)
async def review_fact(
    space_id: UUID,
    project_id: UUID,
    entity_id: UUID,
    update: FactReviewUpdate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TenderFactResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
    item = await _workflow(session).fact(
        user.organization_id, space_id, project_id, entity_id, user.id, update
    )
    return TenderFactResponse.model_validate(item)


__all__ = ["router"]
