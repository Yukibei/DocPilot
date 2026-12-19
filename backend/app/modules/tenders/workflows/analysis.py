"""招标分析任务提交事务。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.modules.tasks.models import Task
from app.modules.tasks.payloads import TenderAnalyzePayload
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tenders.domain.status import TenderProjectStatus
from app.modules.tenders.persistence.project_repository import TenderProjectRepository

_BUSY = frozenset({
    TenderProjectStatus.QUEUED,
    TenderProjectStatus.EXTRACTING,
    TenderProjectStatus.GENERATING,
    TenderProjectStatus.VERIFYING,
})


class TenderAnalysisWorkflow:
    def __init__(
        self,
        projects: TenderProjectRepository,
        tasks: TaskRepository,
    ) -> None:
        self._projects = projects
        self._tasks = tasks

    async def start(
        self,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        project_id: UUID,
    ) -> Task:
        project = await self._projects.visible_project(
            organization_id, space_id, project_id
        )
        if project is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "招标处理项目不存在")
        if project.status in _BUSY:
            raise HTTPException(status.HTTP_409_CONFLICT, "项目已有任务正在执行")
        task = await self._tasks.create(
            organization_id,
            user_id,
            space_id,
            TenderAnalyzePayload(project_id=project_id),
            max_retries=2,
        )
        await self._projects.queue_analysis(project, task)
        await self._projects.commit()
        return task


__all__ = ["TenderAnalysisWorkflow"]
