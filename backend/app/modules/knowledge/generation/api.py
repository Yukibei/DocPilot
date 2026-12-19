"""生成任务的 HTTP 接口。

一次生成耗时约一到两分钟，因此采用后台任务加轮询：任务状态保存在进程内存中。
POC 阶段后端单进程运行，够用；将来多 worker 部署时必须换成 Redis 等共享存储。
"""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app.config import BASE_DIR, settings
from app.modules.knowledge.assembly.docx_writer import render_document
from app.modules.knowledge.contracts import QDRANT_URL, GenerationResult, ProgressEvent
from app.modules.knowledge.generation.orchestrator import (
    generate_document,
    generate_from_tender,
)
from app.modules.knowledge.intake.tender_api import get_tender_outline
from app.modules.knowledge.logging_setup import configure_logger
from app.modules.knowledge.task_store import TaskStore


ProgressSink = Callable[[ProgressEvent], None]


router = APIRouter(prefix="/generation", tags=["knowledge"])

LOGGER_NAME = "docpilot.knowledge.generation_api"
OUTPUT_DIR = settings.workspace / "knowledge"
LOG_FILE = BASE_DIR.parent / "logs/knowledge/generate-api.log"


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=8, ge=1, le=30)
    source_sha256s: tuple[str, ...] = Field(default=())


class ParagraphView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    citations: tuple[str, ...]
    is_unsupported: bool


class SectionView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    heading: str
    paragraphs: tuple[ParagraphView, ...]


class CitedEvidenceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    chunk_id: str
    section_path: tuple[str, ...]
    locator: str
    reuse_policy: str
    text: str


class VerificationView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: str
    passed: bool
    complete: bool
    citation_coverage: float
    unsupported_claims: int
    number_conflicts: int
    unsupported_notices: int
    requirement_total: int
    requirement_answered: int
    issues: tuple[str, ...]


class GenerationView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    sections: tuple[SectionView, ...]
    evidences: tuple[CitedEvidenceView, ...]
    verification: VerificationView


class TaskState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    status: str
    events: list[ProgressEvent] = Field(default_factory=list)
    result: GenerationView | None = None
    error: str | None = None
    downloadable: bool = False


_TASKS: dict[str, TaskState] = {}
_STORE = TaskStore("generation")


def _track(state: TaskState) -> ProgressSink:
    """进度事件既要即时反映在内存态，也要落盘，否则重启会丢掉整个执行轨迹。"""

    def sink(event: ProgressEvent) -> None:
        state.events.append(event)
        asyncio.create_task(_STORE.save(state.task_id, state))

    return sink


async def _get_state(task_id: str) -> TaskState | None:
    state = _TASKS.get(task_id)
    if state is not None:
        return state
    return await _STORE.load(task_id, TaskState)


def _to_view(result: GenerationResult) -> GenerationView:
    labels = {
        evidence.chunk_id: f"E{index}"
        for index, evidence in enumerate(result.evidences, start=1)
    }
    return GenerationView(
        title=result.title,
        sections=tuple(
            SectionView(
                heading=section.heading,
                paragraphs=tuple(
                    ParagraphView(
                        text=paragraph.text,
                        citations=tuple(
                            labels[chunk_id]
                            for chunk_id in paragraph.evidence_ids
                            if chunk_id in labels
                        ),
                        is_unsupported=paragraph.is_unsupported,
                    )
                    for paragraph in section.paragraphs
                ),
            )
            for section in result.sections
        ),
        evidences=tuple(
            CitedEvidenceView(
                label=labels[evidence.chunk_id],
                chunk_id=evidence.chunk_id,
                section_path=evidence.section_path,
                locator=evidence.locator,
                reuse_policy=evidence.reuse_policy,
                text=evidence.normalized_text,
            )
            for evidence in result.evidences
        ),
        verification=VerificationView(
            verdict=result.verification.verdict,
            passed=result.verification.passed,
            complete=result.verification.complete,
            citation_coverage=result.verification.citation_coverage,
            unsupported_claims=result.verification.unsupported_claims,
            number_conflicts=result.verification.number_conflicts,
            unsupported_notices=result.verification.unsupported_notices,
            requirement_total=result.verification.requirement_total,
            requirement_answered=result.verification.requirement_answered,
            issues=tuple(
                f"第 {issue.paragraph_index + 1} 段[{issue.kind}] {issue.detail}"
                for issue in result.verification.issues
            ),
        ),
    )


def _output_path(task_id: str) -> Path:
    return OUTPUT_DIR / f"知识库生成文档-{task_id[:8]}.docx"


async def _run_task(task_id: str, payload: GenerateRequest) -> None:
    state = _TASKS[task_id]
    logger = configure_logger(LOGGER_NAME, LOG_FILE)
    try:
        result = await generate_document(
            requirement=payload.requirement,
            qdrant_url=QDRANT_URL,
            top_k=payload.top_k,
            logger=logger,
            on_progress=_track(state),
            source_sha256s=payload.source_sha256s,
        )
        await _complete(task_id, state, result)
    except Exception as error:  # noqa: BLE001 - 失败原因需要原样回传给界面
        logger.exception("生成任务失败")
        state.status = "failed"
        state.error = f"{type(error).__name__}: {error}"
    finally:
        await _STORE.save(task_id, state)


async def _complete(task_id: str, state: TaskState, result: GenerationResult) -> None:
    # 组装是独立耗时阶段，必须单独上报，否则界面上「七个阶段」名不副实
    state.events.append(
        ProgressEvent(stage="assembling", detail="正在组装 Word 文档与引用附录", percent=95)
    )
    await _STORE.save(task_id, state)
    await asyncio.to_thread(render_document, result, _output_path(task_id))
    state.result = _to_view(result)
    state.downloadable = True
    state.status = result.verification.verdict
    state.events.append(
        ProgressEvent(
            stage="done",
            detail=_verdict_detail(result.verification.verdict),
            percent=100,
        )
    )


def _verdict_detail(verdict: str) -> str:
    if verdict == "passed":
        return "生成完成，可查看引用并下载文档"
    if verdict == "needs_supplement":
        return "生成完成，但存在待补充缺口或招标要求未全覆盖，产出为待补稿"
    return "核验未通过，产出为拦截稿，请人工处理后再使用"


@router.post("/tasks", response_model=TaskState)
async def create_task(payload: GenerateRequest) -> TaskState:
    task_id = str(uuid.uuid4())
    state = TaskState(task_id=task_id, status="running")
    _TASKS[task_id] = state
    await _STORE.save(task_id, state)
    asyncio.create_task(_run_task(task_id, payload))
    return state


@router.get("/tasks/{task_id}", response_model=TaskState)
async def read_task(task_id: str) -> TaskState:
    state = await _get_state(task_id)
    if state is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return state


@router.get("/tasks/{task_id}/download")
async def download_task(task_id: str) -> FileResponse:
    state = await _get_state(task_id)
    if state is None or not state.downloadable:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档尚未生成")
    path = _output_path(task_id)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档文件已丢失")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=path.name,
    )


class TenderGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tender_task_id: str = Field(min_length=1)
    headings: tuple[str, ...] = Field(default=())
    top_k: int = Field(default=8, ge=1, le=30)
    source_sha256s: tuple[str, ...] = Field(default=())


async def _run_tender_task(task_id: str, payload: TenderGenerateRequest) -> None:
    state = _TASKS[task_id]
    logger = configure_logger(LOGGER_NAME, LOG_FILE)
    try:
        outline = await get_tender_outline(payload.tender_task_id)
        if outline is None:
            raise ValueError("招标文件尚未解析完成或任务已失效")
        result = await generate_from_tender(
            outline=outline,
            selected_headings=payload.headings,
            qdrant_url=QDRANT_URL,
            top_k=payload.top_k,
            logger=logger,
            on_progress=_track(state),
            source_sha256s=payload.source_sha256s,
        )
        await _complete(task_id, state, result)
    except Exception as error:  # noqa: BLE001 - 失败原因需要原样回传给界面
        logger.exception("招标应答生成失败")
        state.status = "failed"
        state.error = f"{type(error).__name__}: {error}"
    finally:
        await _STORE.save(task_id, state)


@router.post("/tasks/from-tender", response_model=TaskState)
async def create_task_from_tender(payload: TenderGenerateRequest) -> TaskState:
    task_id = str(uuid.uuid4())
    state = TaskState(task_id=task_id, status="running")
    _TASKS[task_id] = state
    await _STORE.save(task_id, state)
    asyncio.create_task(_run_tender_task(task_id, payload))
    return state
