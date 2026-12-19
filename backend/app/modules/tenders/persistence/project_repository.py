"""招标处理项目仓储与事务边界。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.locks import advisory_lock_key
from app.modules.tenders.domain.status import TenderProjectStatus
from app.modules.tenders.persistence.project_models import TenderProject
from app.modules.tasks.models import Task


class TenderProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def acquire_idempotency_lock(
        self, organization_id: UUID, space_id: UUID, user_id: UUID, key: str
    ) -> None:
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": advisory_lock_key(organization_id, space_id, user_id, key)},
        )

    async def idempotent_project(
        self, organization_id: UUID, space_id: UUID, user_id: UUID, key: str
    ) -> TenderProject | None:
        return await self._session.scalar(select(TenderProject).where(
            TenderProject.organization_id == organization_id,
            TenderProject.space_id == space_id,
            TenderProject.created_by_user_id == user_id,
            TenderProject.idempotency_key == key,
        ))

    async def create_uploaded(
        self,
        *,
        project_id: UUID,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        title: str,
        filename: str,
        content_type: str,
        storage_key: str,
        size_bytes: int,
        sha256: str,
        idempotency_key: str,
    ) -> TenderProject:
        project = TenderProject(
            id=project_id,
            organization_id=organization_id,
            space_id=space_id,
            created_by_user_id=user_id,
            title=title,
            original_filename=filename,
            content_type=content_type,
            source_storage_key=storage_key,
            source_size_bytes=size_bytes,
            source_sha256=sha256,
            idempotency_key=idempotency_key,
            status=TenderProjectStatus.UPLOADED,
            progress=0,
        )
        self._session.add(project)
        await self._session.flush()
        return project

    async def visible_project(
        self, organization_id: UUID, space_id: UUID, project_id: UUID
    ) -> TenderProject | None:
        return await self._session.scalar(select(TenderProject).where(
            TenderProject.id == project_id,
            TenderProject.organization_id == organization_id,
            TenderProject.space_id == space_id,
        ))

    async def list_visible(
        self,
        organization_id: UUID,
        space_id: UUID,
        page: int,
        page_size: int,
    ) -> tuple[list[TenderProject], int]:
        filters = (
            TenderProject.organization_id == organization_id,
            TenderProject.space_id == space_id,
        )
        total = await self._session.scalar(
            select(func.count()).select_from(TenderProject).where(*filters)
        )
        items = await self._session.scalars(
            select(TenderProject)
            .where(*filters)
            .order_by(TenderProject.updated_at.desc(), TenderProject.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(items), int(total or 0)

    async def queue_analysis(self, project: TenderProject, task: Task) -> None:
        project.status = TenderProjectStatus.QUEUED
        project.progress = 0
        project.last_task_id = task.id
        project.error_message = None
        await self._session.flush()

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()


__all__ = ["TenderProjectRepository"]
