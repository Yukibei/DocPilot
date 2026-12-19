"""Worker 向持久任务和项目活动流同步报告进度。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tasks.repositories.state import ClaimedTask, TaskRepository
from app.modules.tenders.activity.models import TenderEventType
from app.modules.tenders.activity.repository import TenderActivityRepository


class TenderTaskReporter:
    def __init__(
        self,
        session: AsyncSession,
        claimed: ClaimedTask,
        project_id: UUID,
    ) -> None:
        self._session = session
        self._claimed = claimed
        self._project_id = project_id

    async def emit(
        self,
        *,
        stage: str,
        progress: int,
        title: str,
        event_type: TenderEventType = TenderEventType.PROGRESS,
        detail: str | None = None,
        page_number: int | None = None,
        item_count: int | None = None,
    ) -> None:
        updated = await TaskRepository(self._session).report_progress(
            self._claimed, stage, progress
        )
        if not updated:
            raise RuntimeError("任务执行权已失效，停止写入进度")
        await TenderActivityRepository(self._session).append_event(
            project_id=self._project_id,
            task_id=self._claimed.task_id,
            event_type=event_type,
            stage=stage,
            progress=progress,
            title=title,
            detail=detail,
            page_number=page_number,
            item_count=item_count,
        )
        await self._session.commit()


__all__ = ["TenderTaskReporter"]
