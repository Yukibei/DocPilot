"""CAD 正式资产查询与安全下载接口。"""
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
from app.modules.knowledge.cad.assets.repository import CadAssetRepository
from app.modules.knowledge.cad.assets.schemas import CadAssetResponse, CadDocumentResponse
from app.modules.spaces.permissions import PermissionCode, ensure_permission
from app.modules.spaces.repository import SpaceRepository


router = APIRouter(prefix="/cad", tags=["knowledge-cad"])


async def authorize_space(
    space_id: UUID,
    user: CurrentUser,
    session: AsyncSession,
    permission: PermissionCode,
) -> None:
    visible = await SpaceRepository(session).authorized_space(
        user.organization_id, user.id, space_id
    )
    if visible is None:
        raise HTTPException(404, "空间不存在")
    await ensure_permission(permission, user, session)


@router.get("/documents", response_model=list[CadDocumentResponse])
async def list_documents(
    space_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> list[CadDocumentResponse]:
    await authorize_space(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    rows = await CadAssetRepository(session).list_visible(user.organization_id, space_id)
    return [CadDocumentResponse.model_validate(row) for row in rows]


@router.get(
    "/documents/{document_id}/runs/{run_id}",
    response_model=CadAssetResponse,
)
async def get_analysis_result(
    space_id: UUID,
    document_id: UUID,
    run_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> CadAssetResponse:
    await authorize_space(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    result = await CadAssetRepository(session).get_visible_result(
        user.organization_id, space_id, document_id, run_id
    )
    if result is None:
        raise HTTPException(404, "CAD 分析版本不存在")
    return CadAssetResponse.from_result(result)


@router.get("/documents/{document_id}/source/download")
async def download_source(
    space_id: UUID,
    document_id: UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> StreamingResponse:
    await authorize_space(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    document = await CadAssetRepository(session).get_visible_document(
        user.organization_id, space_id, document_id
    )
    if document is None:
        raise HTTPException(404, "CAD 文档不存在")
    return _download(
        request.app.state.object_storage,
        document.source_storage_key,
        document.original_filename,
        document.content_type,
        document.source_size_bytes,
        "cad-source.dwg",
    )


@router.get(
    "/documents/{document_id}/runs/{run_id}/artifacts/{artifact_id}/download"
)
async def download_artifact(
    space_id: UUID,
    document_id: UUID,
    run_id: UUID,
    artifact_id: UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> StreamingResponse:
    await authorize_space(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    artifact = await CadAssetRepository(session).get_visible_artifact(
        user.organization_id, space_id, document_id, run_id, artifact_id
    )
    if artifact is None:
        raise HTTPException(404, "CAD 产物不存在")
    return _download(
        request.app.state.object_storage,
        artifact.storage_key,
        artifact.filename,
        artifact.content_type,
        artifact.size_bytes,
        "cad-artifact.bin",
    )


def _download(
    storage: ObjectStorage,
    key: str,
    filename: str,
    content_type: str,
    size_bytes: int,
    fallback_name: str,
) -> StreamingResponse:
    encoded = quote(filename, safe="")
    return StreamingResponse(
        storage.iter_object(key),
        media_type=content_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename={fallback_name}; filename*=UTF-8''{encoded}"
            ),
            "Content-Length": str(size_bytes),
        },
    )


__all__ = ["authorize_space", "router"]
