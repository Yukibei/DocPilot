"""招标项目持久活动流与对话路由。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode
from app.modules.tenders.activity import (
    TenderActivityRepository,
    TenderEventType,
    TenderMessageRole,
)
from app.modules.tenders.persistence.project_repository import TenderProjectRepository
from app.modules.tenders.routes.common import authorize, ensure_visible_project
from app.modules.tenders.schemas.activity import (
    TenderMessageCreate,
    TenderMessageResponse,
    TenderTaskEventPage,
    TenderTaskEventResponse,
)

router = APIRouter()


@router.get("/{project_id}/events", response_model=TenderTaskEventPage)
async def list_events(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    after_sequence: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> TenderTaskEventPage:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    await ensure_visible_project(user.organization_id, space_id, project_id, session)
    items = await TenderActivityRepository(session).events_after(
        project_id, after_sequence, limit
    )
    responses = tuple(TenderTaskEventResponse.model_validate(item) for item in items)
    return TenderTaskEventPage(
        items=responses,
        next_sequence=responses[-1].sequence if responses else after_sequence,
    )


@router.get("/{project_id}/messages", response_model=tuple[TenderMessageResponse, ...])
async def list_messages(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> tuple[TenderMessageResponse, ...]:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    await ensure_visible_project(user.organization_id, space_id, project_id, session)
    items = await TenderActivityRepository(session).messages(project_id, limit)
    return tuple(TenderMessageResponse.model_validate(item) for item in items)


@router.post(
    "/{project_id}/messages",
    response_model=TenderMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_message(
    space_id: UUID,
    project_id: UUID,
    body: TenderMessageCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TenderMessageResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
    project = await TenderProjectRepository(session).visible_project(
        user.organization_id, space_id, project_id
    )
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "招标处理项目不存在")
    content = body.content.strip()
    if not content:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "消息不能为空")
    repository = TenderActivityRepository(session)
    message = await repository.add_message(
        project_id=project_id,
        role=TenderMessageRole.USER,
        content=content,
        user_id=user.id,
        task_id=project.last_task_id,
    )
    await repository.append_event(
        project_id=project_id,
        task_id=project.last_task_id,
        event_type=TenderEventType.STATUS,
        stage="instruction_received",
        progress=project.progress,
        title="用户追加了处理要求",
        detail=content[:2_000],
    )
    return TenderMessageResponse.model_validate(message)


__all__ = ["router"]
