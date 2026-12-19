"""CAD 资产的租户可见性查询与事务写入。"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.knowledge.cad.assets.models import CadAnalysisRun, CadArtifact, CadDocument
from app.modules.knowledge.cad.contracts import SteelCadReport


@dataclass(frozen=True, slots=True)
class CadArtifactRecord:
    artifact_type: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_key: str


@dataclass(frozen=True, slots=True)
class CadAssetResult:
    document: CadDocument
    run: CadAnalysisRun
    artifacts: tuple[CadArtifact, ...]


class CadAssetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_processing(
        self,
        *,
        document_id: UUID,
        run_id: UUID,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        filename: str,
        content_type: str,
        storage_key: str,
        size_bytes: int,
        sha256: str,
    ) -> CadAssetResult:
        document = CadDocument(
            id=document_id,
            organization_id=organization_id,
            space_id=space_id,
            created_by_user_id=user_id,
            original_filename=filename,
            content_type=content_type,
            source_storage_key=storage_key,
            source_size_bytes=size_bytes,
            source_sha256=sha256,
            source_version_number=1,
            current_analysis_version=1,
            status="processing",
        )
        self._session.add(document)
        await self._session.flush()
        run = CadAnalysisRun(
            id=run_id,
            document_id=document_id,
            version_number=1,
            status="processing",
        )
        self._session.add(run)
        await self._session.flush()
        return CadAssetResult(document, run, ())

    async def mark_ready(
        self,
        document_id: UUID,
        run_id: UUID,
        report: SteelCadReport,
        report_storage_key: str,
        review_required_count: int,
        artifacts: tuple[CadArtifactRecord, ...],
    ) -> CadAssetResult:
        document = await self._session.get(CadDocument, document_id)
        run = await self._session.get(CadAnalysisRun, run_id)
        if document is None or run is None:
            raise RuntimeError("CAD 资产记录不存在")
        document.status = "ready"
        document.error_message = None
        run.status = "ready"
        run.schema_version = report.schema_version
        run.parser_version = report.parser_version
        run.report_storage_key = report_storage_key
        run.drawing_count = report.source_file_count
        run.title_field_count = len(report.title_fields)
        run.axis_count = len(report.axes)
        run.axis_group_count = len(report.axis_groups)
        run.member_candidate_count = len(report.member_candidates)
        run.member_count = len(report.members)
        run.dimension_count = len(report.dimensions)
        run.weld_count = len(report.welds)
        run.material_count = len(report.materials)
        run.review_required_count = review_required_count
        run.error_message = None
        rows = tuple(CadArtifact(
            analysis_run_id=run_id,
            artifact_type=record.artifact_type,
            filename=record.filename,
            content_type=record.content_type,
            size_bytes=record.size_bytes,
            sha256=record.sha256,
            storage_key=record.storage_key,
        ) for record in artifacts)
        self._session.add_all(rows)
        await self._session.flush()
        return CadAssetResult(document, run, rows)

    async def mark_failed(self, document_id: UUID, run_id: UUID, message: str) -> None:
        document = await self._session.get(CadDocument, document_id)
        run = await self._session.get(CadAnalysisRun, run_id)
        if document is not None:
            document.status = "failed"
            document.error_message = message[:2000]
        if run is not None:
            run.status = "failed"
            run.error_message = message[:2000]
        await self._session.flush()

    async def list_visible(
        self, organization_id: UUID, space_id: UUID
    ) -> list[CadDocument]:
        rows = await self._session.scalars(
            select(CadDocument)
            .where(
                CadDocument.organization_id == organization_id,
                CadDocument.space_id == space_id,
            )
            .order_by(CadDocument.created_at.desc())
        )
        return list(rows)

    async def get_visible_document(
        self, organization_id: UUID, space_id: UUID, document_id: UUID
    ) -> CadDocument | None:
        return await self._session.scalar(
            select(CadDocument).where(
                CadDocument.id == document_id,
                CadDocument.organization_id == organization_id,
                CadDocument.space_id == space_id,
            )
        )

    async def get_visible_result(
        self,
        organization_id: UUID,
        space_id: UUID,
        document_id: UUID,
        run_id: UUID,
    ) -> CadAssetResult | None:
        document = await self.get_visible_document(
            organization_id, space_id, document_id
        )
        if document is None:
            return None
        run = await self._session.scalar(
            select(CadAnalysisRun).where(
                CadAnalysisRun.id == run_id,
                CadAnalysisRun.document_id == document_id,
            )
        )
        if run is None:
            return None
        artifacts = tuple(await self._session.scalars(
            select(CadArtifact)
            .where(CadArtifact.analysis_run_id == run_id)
            .order_by(CadArtifact.created_at, CadArtifact.artifact_type)
        ))
        return CadAssetResult(document, run, artifacts)

    async def get_visible_artifact(
        self,
        organization_id: UUID,
        space_id: UUID,
        document_id: UUID,
        run_id: UUID,
        artifact_id: UUID,
    ) -> CadArtifact | None:
        result = await self.get_visible_result(
            organization_id, space_id, document_id, run_id
        )
        if result is None:
            return None
        return next((item for item in result.artifacts if item.id == artifact_id), None)

    async def commit(self) -> None:
        await self._session.commit()

    async def refresh_result(self, result: CadAssetResult) -> None:
        await self._session.refresh(result.document)
        await self._session.refresh(result.run)
        for artifact in result.artifacts:
            await self._session.refresh(artifact)

    async def rollback(self) -> None:
        await self._session.rollback()


__all__ = ["CadArtifactRecord", "CadAssetRepository", "CadAssetResult"]
