"""Word 生成、产物列表与安全下载路由。"""
from __future__ import annotations

from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.storage.port import ObjectStorage
from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tasks.schemas import TaskResponse
from app.modules.tenders.persistence.artifacts import TenderArtifactRepository
from app.modules.tenders.routes.common import authorize
from app.modules.tenders.schemas import TenderArtifactResponse
from app.modules.tenders.workflows import TenderGenerationWorkflow

router = APIRouter()


@router.post("/{project_id}/generate", response_model=TaskResponse, status_code=202)
async def generate_tender_documents(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TaskResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
    task = await TenderGenerationWorkflow(
        TenderArtifactRepository(session), TaskRepository(session)
    ).start(user.organization_id, space_id, user.id, project_id)
    return TaskResponse.model_validate(task)


@router.get("/{project_id}/artifacts", response_model=list[TenderArtifactResponse])
async def list_artifacts(
    space_id: UUID,
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> list[TenderArtifactResponse]:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    items = await TenderArtifactRepository(session).list_visible(
        user.organization_id, space_id, project_id
    )
    return [TenderArtifactResponse.model_validate(item) for item in items]


@router.get("/{project_id}/artifacts/{artifact_id}/download")
async def download_artifact(
    space_id: UUID,
    project_id: UUID,
    artifact_id: UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> StreamingResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    artifact = await TenderArtifactRepository(session).get_visible(
        user.organization_id, space_id, project_id, artifact_id
    )
    if artifact is None:
        raise HTTPException(404, "招标产物不存在")
    storage: ObjectStorage = request.app.state.object_storage
    encoded = quote(artifact.filename, safe="")
    return StreamingResponse(
        storage.iter_object(artifact.storage_key),
        media_type=artifact.content_type,
        headers={
            "Content-Disposition": (
                "attachment; filename=tender-artifact.docx; "
                f"filename*=UTF-8''{encoded}"
            ),
            "Content-Length": str(artifact.size_bytes),
        },
    )


__all__ = ["router"]
