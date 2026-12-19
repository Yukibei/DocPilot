"""招标文件快速处理、进度和下载接口。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode
from app.modules.tenders.preview import TenderPreviewService
from app.modules.tenders.preview.models import PreviewDocumentKind, PreviewTask, PreviewTaskStatus
from app.modules.tenders.routes.common import authorize
from app.modules.tenders.schemas.preview import (
    TenderPreviewDocumentResponse,
    TenderPreviewTaskResponse,
)

router = APIRouter(prefix="/preview")


def _service(request: Request) -> TenderPreviewService:
    return request.app.state.tender_preview_service


def _response(
    service: TenderPreviewService, space_id: UUID, task: PreviewTask
) -> TenderPreviewTaskResponse:
    status = service.status(task)
    progress = service.progress(task)
    elapsed, duration, next_release = service.timing(task)
    available = service.available_documents(task)
    documents = tuple(
            TenderPreviewDocumentResponse(
                kind=document.kind,
                filename=document.filename,
                download_url=(
                    f"/api/v2/spaces/{space_id}/tenders/preview/{task.id}"
                    f"/documents/{document.kind.value}"
                ),
            )
            for document in available
        )
    return TenderPreviewTaskResponse(
        id=task.id,
        title=task.title,
        source_filename=task.source_filename,
        source_size_bytes=task.source_size_bytes,
        status=status,
        progress=progress,
        stage=_stage(progress, len(documents)),
        elapsed_seconds=elapsed,
        total_duration_seconds=duration,
        next_release_seconds=next_release,
        release_schedule_seconds=task.release_offsets_seconds,
        created_at=task.created_at,
        documents=documents,
    )


def _stage(progress: int, available_count: int) -> str:
    if available_count >= 3:
        return "三个 Word 已就绪"
    if available_count == 2:
        return "第二份 Word 已就绪，继续编制投标文件"
    if available_count == 1:
        return "第一份 Word 已就绪，继续提取第三章"
    if progress >= 20:
        return "归并必须条款与风险证据"
    return "校验 PDF 并建立页面索引"


@router.post("", response_model=TenderPreviewTaskResponse, status_code=202)
async def create_preview(
    space_id: UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    title: Annotated[str, Form(max_length=500)],
    file: Annotated[UploadFile, File()],
) -> TenderPreviewTaskResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
    task = await _service(request).create(
        organization_id=user.organization_id,
        space_id=space_id,
        user_id=user.id,
        title=title,
        upload=file,
    )
    return _response(_service(request), space_id, task)


@router.get("/{task_id}", response_model=TenderPreviewTaskResponse)
async def get_preview(
    space_id: UUID,
    task_id: UUID,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> TenderPreviewTaskResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    service = _service(request)
    task = service.get_visible(task_id, user.organization_id, space_id, user.id)
    return _response(service, space_id, task)


@router.get("/{task_id}/documents/{kind}")
async def download_preview_document(
    space_id: UUID,
    task_id: UUID,
    kind: PreviewDocumentKind,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> FileResponse:
    await authorize(space_id, user, session, PermissionCode.DOCUMENT_DOWNLOAD)
    service = _service(request)
    task = service.get_visible(task_id, user.organization_id, space_id, user.id)
    document = service.document(task, kind)
    return FileResponse(
        document.path,
        filename=document.filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


__all__ = ["router"]
