"""生成门禁数据、项目状态与产物记录仓储。"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tenders.domain.status import (
    ArtifactQaStatus,
    TenderArtifactType,
    TenderProjectStatus,
)
from app.modules.tenders.persistence.analysis_models import (
    TenderChapter,
    TenderClause,
    TenderFactRecord,
)
from app.modules.tenders.persistence.artifact_models import TenderArtifact
from app.modules.tenders.persistence.project_models import TenderProject


@dataclass(frozen=True, slots=True)
class GenerationSourceData:
    project: TenderProject
    chapters: tuple[TenderChapter, ...]
    clauses: tuple[TenderClause, ...]
    facts: tuple[TenderFactRecord, ...]


class TenderArtifactRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def generation_source(
        self, organization_id: UUID, project_id: UUID, *, lock: bool = False
    ) -> GenerationSourceData | None:
        statement = select(TenderProject).where(
            TenderProject.id == project_id,
            TenderProject.organization_id == organization_id,
        )
        project = await self._session.scalar(
            statement.with_for_update() if lock else statement
        )
        if project is None:
            return None
        chapters = tuple(await self._session.scalars(
            select(TenderChapter)
            .where(TenderChapter.project_id == project_id)
            .order_by(TenderChapter.chapter_number)
        ))
        clauses = tuple(await self._session.scalars(
            select(TenderClause)
            .where(TenderClause.project_id == project_id)
            .order_by(TenderClause.page_number, TenderClause.start_offset)
        ))
        facts = tuple(await self._session.scalars(
            select(TenderFactRecord)
            .where(TenderFactRecord.project_id == project_id)
            .order_by(TenderFactRecord.fact_key)
        ))
        return GenerationSourceData(project, chapters, clauses, facts)

    async def next_version(
        self, project_id: UUID, artifact_types: tuple[TenderArtifactType, ...]
    ) -> int:
        current = await self._session.scalar(
            select(func.max(TenderArtifact.version_number)).where(
                TenderArtifact.project_id == project_id,
                TenderArtifact.artifact_type.in_(artifact_types),
            )
        )
        return int(current or 0) + 1

    async def add_artifact(
        self,
        *,
        project_id: UUID,
        artifact_type: TenderArtifactType,
        version: int,
        storage_key: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
    ) -> TenderArtifact:
        artifact = TenderArtifact(
            project_id=project_id,
            artifact_type=artifact_type,
            version_number=version,
            storage_key=storage_key,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            qa_status=ArtifactQaStatus.PENDING,
        )
        self._session.add(artifact)
        await self._session.flush()
        return artifact

    async def list_visible(
        self, organization_id: UUID, space_id: UUID, project_id: UUID
    ) -> list[TenderArtifact]:
        result = await self._session.scalars(
            select(TenderArtifact)
            .join(TenderProject, TenderProject.id == TenderArtifact.project_id)
            .where(
                TenderArtifact.project_id == project_id,
                TenderProject.organization_id == organization_id,
                TenderProject.space_id == space_id,
            )
            .order_by(
                TenderArtifact.version_number.desc(),
                TenderArtifact.artifact_type,
            )
        )
        return list(result)

    async def get_visible(
        self,
        organization_id: UUID,
        space_id: UUID,
        project_id: UUID,
        artifact_id: UUID,
    ) -> TenderArtifact | None:
        return await self._session.scalar(
            select(TenderArtifact)
            .join(TenderProject, TenderProject.id == TenderArtifact.project_id)
            .where(
                TenderArtifact.id == artifact_id,
                TenderArtifact.project_id == project_id,
                TenderProject.organization_id == organization_id,
                TenderProject.space_id == space_id,
            )
        )

    async def mark_generating(self, project: TenderProject) -> None:
        project.status = TenderProjectStatus.GENERATING
        project.progress = 10
        project.error_message = None
        await self._session.flush()

    async def queue_generation(self, project: TenderProject, task_id: UUID) -> None:
        project.status = TenderProjectStatus.QUEUED
        project.progress = 0
        project.last_task_id = task_id
        project.error_message = None
        await self._session.flush()

    async def mark_succeeded(self, project: TenderProject) -> None:
        project.status = TenderProjectStatus.SUCCEEDED
        project.progress = 100
        project.error_message = None
        await self._session.flush()

    async def mark_failed(self, project: TenderProject, message: str) -> None:
        project.status = TenderProjectStatus.FAILED
        project.error_message = message[:2000]
        await self._session.flush()


__all__ = ["GenerationSourceData", "TenderArtifactRepository"]
