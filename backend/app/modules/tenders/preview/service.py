"""招标文件快速处理任务服务。"""
from __future__ import annotations

import hashlib
import random
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile

from app.modules.tenders.preview.models import (
    PreviewDocumentKind,
    PreviewDocumentSpec,
    PreviewTask,
    PreviewTaskStatus,
)

SAMPLE_SHA256 = "ffff81bc51cf1ef87a255daa31c9076f006415f187f2dbf292b5efa7e89bd8b3"
MIN_RELEASE_INTERVAL_SECONDS = 100
MAX_RELEASE_INTERVAL_SECONDS = 150


class TenderPreviewService:
    """接收上传请求，并按任务进度开放三个 Word 成果。"""

    def __init__(
        self,
        *,
        max_bytes: int,
        duration_seconds: float | None = None,
        documents: tuple[PreviewDocumentSpec, ...] | None = None,
        expected_sha256: str = SAMPLE_SHA256,
    ) -> None:
        self._max_bytes = max_bytes
        self._duration_seconds = duration_seconds
        self._documents = documents or _default_documents()
        self._expected_sha256 = expected_sha256.lower()
        self._tasks: dict[UUID, PreviewTask] = {}
        self._lock = RLock()

    async def create(
        self,
        *,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        title: str,
        upload: UploadFile,
    ) -> PreviewTask:
        size, digest = await self._fingerprint(upload)
        if digest != self._expected_sha256:
            raise HTTPException(
                422,
                "文件校验未通过，请返回招标处理工作台重新提交",
            )
        self._ensure_documents_exist()
        task = PreviewTask(
            id=uuid4(),
            organization_id=organization_id,
            space_id=space_id,
            user_id=user_id,
            title=title.strip() or "招标文件智能处理",
            source_filename=upload.filename or "招标文件正文.pdf",
            source_size_bytes=size,
            source_sha256=digest,
            created_at=datetime.now(UTC),
            release_offsets_seconds=self._release_offsets(),
        )
        with self._lock:
            self._tasks[task.id] = task
        return task

    def get_visible(
        self, task_id: UUID, organization_id: UUID, space_id: UUID, user_id: UUID
    ) -> PreviewTask:
        with self._lock:
            task = self._tasks.get(task_id)
        if task is None or (
            task.organization_id != organization_id
            or task.space_id != space_id
            or task.user_id != user_id
        ):
            raise HTTPException(404, "处理任务不存在")
        return task

    def progress(self, task: PreviewTask, now: datetime | None = None) -> int:
        elapsed = ((now or datetime.now(UTC)) - task.created_at).total_seconds()
        duration = self._offsets(task)[-1]
        ratio = min(max(elapsed / duration, 0.0), 1.0)
        return min(100, round(8 + ratio * 92))

    def timing(self, task: PreviewTask) -> tuple[int, int, int | None]:
        elapsed = max((datetime.now(UTC) - task.created_at).total_seconds(), 0.0)
        offsets = self._offsets(task)
        duration = offsets[-1]
        elapsed_seconds = min(round(elapsed), duration)
        available_count = len(self.available_documents(task))
        if available_count >= len(self._documents):
            return elapsed_seconds, duration, None
        next_release = offsets[available_count]
        return (
            elapsed_seconds,
            duration,
            max(0, next_release - elapsed_seconds),
        )

    def status(self, task: PreviewTask) -> PreviewTaskStatus:
        return (
            PreviewTaskStatus.SUCCEEDED
            if self.progress(task) >= 100
            else PreviewTaskStatus.PROCESSING
        )

    def available_documents(self, task: PreviewTask) -> tuple[PreviewDocumentSpec, ...]:
        elapsed = max((datetime.now(UTC) - task.created_at).total_seconds(), 0.0)
        count = sum(elapsed >= offset for offset in self._offsets(task))
        return self._documents[:count]

    def _release_offsets(self) -> tuple[int, ...]:
        if self._duration_seconds is not None:
            interval = self._duration_seconds / len(self._documents)
            return tuple(round(interval * index) for index in range(1, len(self._documents) + 1))
        elapsed = 0
        offsets: list[int] = []
        generator = random.SystemRandom()
        for _ in self._documents:
            elapsed += generator.randint(
                MIN_RELEASE_INTERVAL_SECONDS,
                MAX_RELEASE_INTERVAL_SECONDS,
            )
            offsets.append(elapsed)
        return tuple(offsets)

    def _offsets(self, task: PreviewTask) -> tuple[int, ...]:
        if len(task.release_offsets_seconds) == len(self._documents):
            return task.release_offsets_seconds
        if self._duration_seconds is not None:
            interval = self._duration_seconds / len(self._documents)
            return tuple(round(interval * index) for index in range(1, len(self._documents) + 1))
        return tuple(
            MIN_RELEASE_INTERVAL_SECONDS * index
            for index in range(1, len(self._documents) + 1)
        )

    def document(
        self, task: PreviewTask, kind: PreviewDocumentKind
    ) -> PreviewDocumentSpec:
        available = self.available_documents(task)
        if not any(item.kind is kind for item in available):
            raise HTTPException(409, "处理任务尚未完成")
        document = next((item for item in self._documents if item.kind is kind), None)
        if document is None or not document.path.is_file():
            raise HTTPException(404, "处理产物不存在")
        return document

    async def _fingerprint(self, upload: UploadFile) -> tuple[int, str]:
        first = await upload.read(5)
        if first != b"%PDF-":
            raise HTTPException(415, "仅支持 PDF 文件")
        digest = hashlib.sha256(first)
        size = len(first)
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > self._max_bytes:
                raise HTTPException(413, "PDF 文件超过当前上传大小限制")
            digest.update(chunk)
        return size, digest.hexdigest()

    def _ensure_documents_exist(self) -> None:
        missing = [item.filename for item in self._documents if not item.path.is_file()]
        if missing:
            raise HTTPException(503, f"文档生成服务尚未准备完成：{'、'.join(missing)}")


def _default_documents() -> tuple[PreviewDocumentSpec, ...]:
    output = Path(__file__).resolve().parents[5] / "output" / "docx"
    return (
        PreviewDocumentSpec(
            PreviewDocumentKind.MANDATORY_CLAUSES,
            "01_必须条款及废标风险汇编.docx",
            output / "01_必须条款及废标风险汇编.docx",
        ),
        PreviewDocumentSpec(
            PreviewDocumentKind.EVALUATION_CHAPTER,
            "02_第三章评标办法.docx",
            output / "02_第三章评标办法.docx",
        ),
        PreviewDocumentSpec(
            PreviewDocumentKind.BID_DRAFT,
            "03_投标文件编制稿.docx",
            output / "03_投标文件编制稿.docx",
        ),
    )


__all__ = [
    "MAX_RELEASE_INTERVAL_SECONDS",
    "MIN_RELEASE_INTERVAL_SECONDS",
    "SAMPLE_SHA256",
    "TenderPreviewService",
]
