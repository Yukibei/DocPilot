"""知识文档上传、后台入库与任务轮询接口。"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from enum import StrEnum
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import BASE_DIR, settings
from app.infrastructure.database.types import DatabaseSessionFactory
from app.infrastructure.storage.port import ObjectStorage
from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.knowledge.cad.assets.router import authorize_space
from app.modules.knowledge.cad.assets.schemas import CadAssetResponse
from app.modules.knowledge.cad.assets.workflow import (
    CadAssetContext,
    analyze_and_archive_cad,
    mark_cad_failed,
    register_cad_source,
)
from app.modules.knowledge.cad.contracts import SteelCadReport
from app.modules.knowledge.contracts import ProgressEvent
from app.modules.knowledge.intake.document_format import WORD_SUFFIXES
from app.modules.knowledge.intake.pipeline import IngestionReport, ingest_document
from app.modules.knowledge.logging_setup import configure_logger
from app.modules.knowledge.task_store import TaskStore
from app.modules.spaces.permissions import PermissionCode


router = APIRouter(prefix="/intake", tags=["knowledge"])

LOGGER_NAME = "docpilot.knowledge.intake_api"
WORKSPACE_ROOT = settings.workspace / "intake"
LOG_FILE = BASE_DIR.parent / "logs/knowledge/intake-api.log"
CAD_SUFFIXES = {".dwg", ".dxf"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}


class IntakeDocumentType(StrEnum):
    STANDARD = "standard"
    HISTORICAL_TECHNICAL_BID = "historical_technical_bid"
    CONSTRUCTION_METHOD = "construction_method"
    HAZARDOUS_PROJECT = "hazardous_project"
    CAD_DRAWING = "cad_drawing"
    IMAGE_DOCUMENT = "image_document"


class IntakeTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    filename: str
    organization_id: UUID | None = None
    space_id: UUID | None = None
    created_by_user_id: UUID | None = None
    document_type: IntakeDocumentType = IntakeDocumentType.STANDARD
    status: str
    events: list[ProgressEvent] = Field(default_factory=list)
    report: IngestionReport | SteelCadReport | None = None
    cad_asset: CadAssetResponse | None = None
    error: str | None = None


_TASKS: dict[str, IntakeTask] = {}
_INTAKE_STORE = TaskStore("intake")


def _track_intake(state: IntakeTask):
    def sink(event: ProgressEvent) -> None:
        state.events.append(event)
        asyncio.create_task(_INTAKE_STORE.save(state.task_id, state))

    return sink


async def _run_task(
    task_id: str,
    stored_path: Path,
    storage: ObjectStorage,
    session_factory: DatabaseSessionFactory,
    cad_asset: CadAssetContext | None,
) -> None:
    state = _TASKS[task_id]
    logger = configure_logger(LOGGER_NAME, LOG_FILE)
    try:
        if state.document_type is IntakeDocumentType.CAD_DRAWING:
            if cad_asset is None:
                raise RuntimeError("CAD 正式资产上下文缺失")
            sink = _track_intake(state)
            state.report, state.cad_asset = await analyze_and_archive_cad(
                context=cad_asset,
                source_path=stored_path,
                storage=storage,
                session_factory=session_factory,
                on_progress=sink,
            )
            sink(ProgressEvent(stage="done", detail="CAD 结构化结果和交付附件已生成", percent=100))
        else:
            state.report = await ingest_document(
                source_path=stored_path,
                workspace=stored_path.parent,
                logger=logger,
                on_progress=_track_intake(state),
                storage=storage,
            )
        state.status = "completed"
    except Exception as error:  # noqa: BLE001 - 失败原因需原样回传给界面
        logger.exception("知识文档入库失败")
        state.status = "failed"
        state.error = f"{type(error).__name__}: {error}"
        if cad_asset is not None:
            try:
                await mark_cad_failed(
                    cad_asset, state.error, storage, session_factory
                )
            except Exception:
                logger.exception("CAD 资产失败状态写入失败")
    finally:
        await _INTAKE_STORE.save(task_id, state)


@router.post("/tasks", response_model=IntakeTask)
async def create_intake_task(
    request: Request,
    file: UploadFile,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
    document_type: Annotated[IntakeDocumentType, Form()] = IntakeDocumentType.STANDARD,
    space_id: Annotated[UUID | None, Form()] = None,
) -> IntakeTask:
    filename = file.filename or "未命名文档"
    suffix = Path(filename).suffix.lower()
    if document_type is IntakeDocumentType.CAD_DRAWING:
        allowed_suffixes = CAD_SUFFIXES
        allowed_text = "DWG / DXF"
    elif document_type is IntakeDocumentType.IMAGE_DOCUMENT:
        allowed_suffixes = WORD_SUFFIXES | IMAGE_SUFFIXES
        allowed_text = "Word 或图片"
    else:
        allowed_suffixes = WORD_SUFFIXES
        allowed_text = "Word"
    if suffix not in allowed_suffixes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"该分类仅支持 {allowed_text} 文件",
        )

    task_id = str(uuid.uuid4())
    workspace = WORKSPACE_ROOT / task_id
    workspace.mkdir(parents=True, exist_ok=True)
    stored_path = workspace / filename
    with stored_path.open("wb") as target:
        shutil.copyfileobj(file.file, target)

    storage: ObjectStorage = request.app.state.object_storage
    cad_context: CadAssetContext | None = None
    cad_response: CadAssetResponse | None = None
    if document_type is IntakeDocumentType.CAD_DRAWING:
        if space_id is None:
            shutil.rmtree(workspace)
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "CAD 图纸必须归属工作空间")
        await authorize_space(space_id, user, session, PermissionCode.DOCUMENT_AI_EDIT)
        try:
            cad_context, cad_response = await register_cad_source(
                organization_id=user.organization_id,
                space_id=space_id,
                user_id=user.id,
                source_path=stored_path,
                filename=filename,
                session=session,
                storage=storage,
            )
        except BaseException:
            shutil.rmtree(workspace)
            raise
    state = IntakeTask(
        task_id=task_id,
        filename=filename,
        organization_id=user.organization_id,
        space_id=space_id,
        created_by_user_id=user.id,
        document_type=document_type,
        status="running",
        cad_asset=cad_response,
    )
    _TASKS[task_id] = state
    await _INTAKE_STORE.save(task_id, state)
    session_factory: DatabaseSessionFactory = request.app.state.database_session_factory
    asyncio.create_task(
        _run_task(task_id, stored_path, storage, session_factory, cad_context)
    )
    return state


@router.get("/tasks/{task_id}", response_model=IntakeTask)
async def read_intake_task(
    task_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> IntakeTask:
    state = _TASKS.get(task_id) or await _INTAKE_STORE.load(task_id, IntakeTask)
    if state is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    if state.created_by_user_id and state.created_by_user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "无权查看该任务")
    if state.space_id:
        await authorize_space(state.space_id, user, session, PermissionCode.DOCUMENT_VIEW)
    return state

