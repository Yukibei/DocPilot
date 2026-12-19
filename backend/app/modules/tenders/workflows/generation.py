"""生成任务提交与人工复核门禁。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.modules.tasks.models import Task
from app.modules.tasks.payloads import TenderGeneratePayload
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tenders.domain.status import TenderProjectStatus
from app.modules.tenders.generation.assembler import (
    GenerationGateViolation,
    assemble_generation_context,
)
from app.modules.tenders.persistence.artifacts import TenderArtifactRepository

_BUSY = frozenset({
    TenderProjectStatus.QUEUED,
    TenderProjectStatus.EXTRACTING,
    TenderProjectStatus.GENERATING,
    TenderProjectStatus.VERIFYING,
})


class TenderGenerationWorkflow:
    def __init__(
        self, artifacts: TenderArtifactRepository, tasks: TaskRepository
    ) -> None:
        self._artifacts = artifacts
        self._tasks = tasks

    async def start(
        self,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        project_id: UUID,
    ) -> Task:
        source = await self._artifacts.generation_source(
            organization_id, project_id, lock=True
        )
        if source is None or source.project.space_id != space_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "招标处理项目不存在")
        if source.project.status in _BUSY:
            raise HTTPException(status.HTTP_409_CONFLICT, "项目已有任务正在执行")
        try:
            assemble_generation_context(source)
        except GenerationGateViolation as exc:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {"code": "generation_review_required", "reasons": exc.reasons},
            ) from exc
        task = await self._tasks.create(
            organization_id,
            user_id,
            space_id,
            TenderGeneratePayload(
                project_id=project_id,
                analysis_revision=source.project.analysis_revision,
            ),
            max_retries=1,
        )
        await self._artifacts.queue_generation(source.project, task.id)
        return task


__all__ = ["TenderGenerationWorkflow"]
