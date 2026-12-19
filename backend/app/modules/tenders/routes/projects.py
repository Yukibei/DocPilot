"""招标项目上传、查询与分析任务路由。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.infrastructure.storage.port import ObjectStorage
from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tasks.schemas import TaskResponse
from app.modules.tenders.persistence.project_repository import TenderProjectRepository
from app.modules.tenders.routes.common import authorize
from app.modules.tenders.schemas import TenderProjectListResponse, TenderProjectResponse
from app.modules.tenders.services.project_service import TenderProjectService
from app.modules.tenders.services.upload_service import TenderUploadService
from app.modules.tenders.workflows import TenderAnalysisWorkflow

router = APIRouter()


@router.get("", response_model=TenderProjectListResponse)
async def list_tenders(
    space_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 30,
) -> TenderProjectListResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    items, total = await TenderProjectRepository(session).list_visible(
        user.organization_id, space_id, page, page_size
    )
    return TenderProjectListResponse(
        items=[TenderProjectResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=TenderProjectResponse, status_code=201)
async def upload_tender(
    space_id: UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    title: Annotated[str, Form(max_length=500)],
    file: Annotated[UploadFile, File()],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=8, max_length=128)
    ],
) -> TenderProjectResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_EDIT)
    storage: ObjectStorage = request.app.state.object_storage
    project = await TenderUploadService(
        session,
        TenderProjectRepository(session),
        storage,
        settings.tender_pdf_max_bytes,
        settings.tender_pdf_max_pages,
    ).upload(
        organization_id=user.organization_id,
        space_id=space_id,
        user_id=user.id,
        title=title,
        upload=file,
        idempotency_key=idempotency_key,
    )
    return TenderProjectResponse.model_validate(project)


@router.get("/{project_id}", response_model=TenderProjectResponse)
async def get_tender(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TenderProjectResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    project = await TenderProjectService(TenderProjectRepository(session)).get(
        user.organization_id, space_id, project_id
    )
    return TenderProjectResponse.model_validate(project)


@router.post("/{project_id}/analyze", response_model=TaskResponse, status_code=202)
async def analyze_tender(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TaskResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
    task = await TenderAnalysisWorkflow(
        TenderProjectRepository(session), TaskRepository(session)
    ).start(user.organization_id, space_id, user.id, project_id)
    return TaskResponse.model_validate(task)


__all__ = ["router"]
