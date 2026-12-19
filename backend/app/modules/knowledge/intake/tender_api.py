"""招标文件解析任务接口。"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict

from app.config import BASE_DIR, settings
from app.modules.knowledge.intake.document_format import WORD_SUFFIXES
from app.modules.knowledge.intake.tender_contracts import TenderOutline
from app.modules.knowledge.intake.tender_parser import (
    build_outline,
    extract_requirements,
    tender_file_sha256,
)
from app.modules.knowledge.logging_setup import configure_logger
from app.modules.knowledge.task_store import TaskStore


router = APIRouter(prefix="/intake/tenders", tags=["knowledge"])
TENDER_ROOT = settings.workspace / "tenders"
LOG_FILE = BASE_DIR.parent / "logs/knowledge/intake-api.log"
LOGGER_NAME = "docpilot.knowledge.intake_api"


class TenderTask(BaseModel):
    """招标文件是生成任务输入，不进入知识库。"""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    filename: str
    status: str
    outline: TenderOutline | None = None
    error: str | None = None


_TENDERS: dict[str, TenderTask] = {}
_TENDER_STORE = TaskStore("tender")
_OUTLINE_STORE = TaskStore("tender-outline")


async def get_tender_outline(task_id: str) -> TenderOutline | None:
    state = _TENDERS.get(task_id)
    if state is not None:
        return state.outline
    stored = await _TENDER_STORE.load(task_id, TenderTask)
    return stored.outline if stored else None


async def _parse_tender(task_id: str, stored_path: Path) -> None:
    state = _TENDERS[task_id]
    logger = configure_logger(LOGGER_NAME, LOG_FILE)
    try:
        fingerprint = await asyncio.to_thread(tender_file_sha256, stored_path)
        cached = await _OUTLINE_STORE.load(fingerprint, TenderOutline)
        if cached is not None:
            logger.info("命中解析缓存：%s", stored_path.name)
            state.outline = cached
            state.status = "completed"
            return
        candidates = await asyncio.to_thread(
            extract_requirements, stored_path, stored_path.parent
        )
        outline = await asyncio.to_thread(
            build_outline, stored_path.name, candidates, logger
        )
        await _OUTLINE_STORE.save(fingerprint, outline)
        state.outline = outline
        state.status = "completed"
    except Exception as error:  # noqa: BLE001 - 失败原因需原样回传给界面
        logger.exception("招标文件解析失败")
        state.status = "failed"
        state.error = f"{type(error).__name__}: {error}"
    finally:
        await _TENDER_STORE.save(task_id, state)


@router.post("", response_model=TenderTask)
async def create_tender_task(file: UploadFile) -> TenderTask:
    filename = file.filename or "未命名招标文件"
    if Path(filename).suffix.lower() not in WORD_SUFFIXES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅支持 Word 格式的招标/比选文件（.doc / .docx）",
        )
    task_id = str(uuid.uuid4())
    workspace = TENDER_ROOT / task_id
    workspace.mkdir(parents=True, exist_ok=True)
    stored_path = workspace / filename
    with stored_path.open("wb") as target:
        shutil.copyfileobj(file.file, target)
    state = TenderTask(task_id=task_id, filename=filename, status="running")
    _TENDERS[task_id] = state
    await _TENDER_STORE.save(task_id, state)
    asyncio.create_task(_parse_tender(task_id, stored_path))
    return state


@router.get("/{task_id}", response_model=TenderTask)
async def read_tender_task(task_id: str) -> TenderTask:
    state = _TENDERS.get(task_id) or await _TENDER_STORE.load(task_id, TenderTask)
    if state is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return state


__all__ = ["get_tender_outline", "router"]
