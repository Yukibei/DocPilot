"""分析快照持久化与项目状态更新。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tenders.domain.models import TenderAnalysisSnapshot
from app.modules.tenders.domain.status import TenderProjectStatus
from app.modules.tenders.persistence.analysis_models import (
    TenderChapter,
    TenderClause,
    TenderFactRecord,
)
from app.modules.tenders.persistence.project_models import TenderProject


class TenderAnalysisRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def project_for_analysis(
        self, organization_id: UUID, project_id: UUID
    ) -> TenderProject | None:
        return await self._session.scalar(
            select(TenderProject).where(
                TenderProject.id == project_id,
                TenderProject.organization_id == organization_id,
            ).with_for_update()
        )

    async def mark_extracting(self, project: TenderProject) -> None:
        project.status = TenderProjectStatus.EXTRACTING
        project.progress = 10
        project.error_message = None
        await self._session.flush()

    async def save_snapshot(
        self,
        project: TenderProject,
        snapshot: TenderAnalysisSnapshot,
        snapshot_storage_key: str,
    ) -> None:
        for model in (TenderChapter, TenderClause, TenderFactRecord):
            await self._session.execute(delete(model).where(model.project_id == project.id))
        self._session.add_all([
            TenderChapter(
                project_id=project.id,
                chapter_number=item.chapter_number,
                title=item.title,
                kind=item.kind.value,
                start_page=item.start_page,
                end_page=item.end_page,
                confidence=item.confidence,
                evidence=list(item.evidence),
            )
            for item in snapshot.chapters
        ])
        self._session.add_all([
            TenderClause(
                project_id=project.id,
                clause_id=item.clause_id,
                text=item.text,
                category=item.category,
                risk_level=item.risk_level,
                reason=item.reason,
                confidence=item.confidence,
                page_number=item.evidence.page_number,
                start_offset=item.evidence.start_offset,
                end_offset=item.evidence.end_offset,
                keyword=item.evidence.keyword,
                evidence_context=item.evidence.context,
                review_status=item.review_status,
            )
            for item in snapshot.clauses
        ])
        self._session.add_all([
            TenderFactRecord(
                project_id=project.id,
                fact_key=item.key,
                label=item.label,
                value=item.value,
                source_page=item.source_page,
                source_text=item.source_text,
                confidence=item.confidence,
                confirmed=item.confirmed,
                placeholder=item.placeholder,
            )
            for item in snapshot.facts.items
        ])
        project.status = TenderProjectStatus.REVIEW_REQUIRED
        project.progress = 100
        project.page_count = snapshot.page_count
        project.analysis_revision += 1
        project.snapshot_storage_key = snapshot_storage_key
        project.schema_version = snapshot.schema_version
        project.analyzer_version = snapshot.provenance.analyzer_version
        project.rule_version = snapshot.provenance.rule_version
        project.model_version = snapshot.provenance.model_version
        project.error_message = None
        await self._session.flush()

    async def mark_failed(self, project: TenderProject, message: str) -> None:
        project.status = TenderProjectStatus.FAILED
        project.error_message = message[:2000]
        await self._session.flush()


__all__ = ["TenderAnalysisRepository"]
