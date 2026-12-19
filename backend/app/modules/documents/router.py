"""文档上传与下载 HTTP 路由。"""
from __future__ import annotations

from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.infrastructure.storage.port import ObjectStorage
from app.modules.documents.repository import DocumentRepository
from app.modules.documents.schemas import DocumentUploadResponse
from app.modules.documents.service import DocumentService
from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode, ensure_permission
from app.modules.spaces.repository import SpaceRepository

router = APIRouter(prefix="/spaces/{space_id}/documents", tags=["documents"])


def _service(request: Request, session: AsyncSession) -> DocumentService:
    storage: ObjectStorage = request.app.state.object_storage
    return DocumentService(DocumentRepository(session), storage, settings.document_max_bytes)


async def _authorize(
    space_id: UUID, user: CurrentUser, session: AsyncSession, permission: PermissionCode
) -> None:
    if await SpaceRepository(session).authorized_space(
        user.organization_id, user.id, space_id
    ) is None:
        from fastapi import HTTPException
        raise HTTPException(404, "空间不存在")
    await ensure_permission(permission, user, session)


@router.post("", response_model=DocumentUploadResponse, status_code=201)
async def upload_document(
    space_id: UUID, request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    title: Annotated[str, Form(max_length=500)],
    file: Annotated[UploadFile, File()],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
) -> DocumentUploadResponse:
    await _authorize(space_id, user, session, PermissionCode.DOCUMENT_EDIT)
    version = await _service(request, session).upload_version_one(
        organization_id=user.organization_id, space_id=space_id,
        user_id=user.id, title=title, upload=file, idempotency_key=idempotency_key,
    )
    return DocumentUploadResponse(
        document_id=version.document_id, version_id=version.version_id,
        version_number=1, storage_key=version.storage_key,
        original_filename=version.original_filename,
        content_type=version.content_type, size_bytes=version.size_bytes,
        sha256=version.sha256,
    )


@router.get("/{document_id}/versions/{version_number}/download")
async def download_document(
    space_id: UUID, document_id: UUID, version_number: int, request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> StreamingResponse:
    await _authorize(space_id, user, session, PermissionCode.DOCUMENT_DOWNLOAD)
    service = _service(request, session)
    version = await service.version(
        space_id=space_id, document_id=document_id, version_number=version_number
    )
    storage: ObjectStorage = request.app.state.object_storage
    encoded = quote(version.original_filename, safe="")
    return StreamingResponse(
        storage.iter_object(version.storage_key), media_type=version.content_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename=source.docx; filename*=UTF-8''{encoded}"
            )
        },
    )


__all__ = ["router"]
