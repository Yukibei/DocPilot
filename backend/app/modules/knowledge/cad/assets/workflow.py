"""CAD 任务从来源注册到产物归档的应用工作流。"""
from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.types import DatabaseSessionFactory
from app.infrastructure.storage.port import ObjectStorage
from app.modules.knowledge.cad.adapter import CadAdapter
from app.modules.knowledge.cad.assets.repository import CadAssetRepository
from app.modules.knowledge.cad.assets.schemas import CadAssetResponse
from app.modules.knowledge.cad.assets.service import CadAssetService
from app.modules.knowledge.cad.contracts import SteelCadReport
from app.modules.knowledge.contracts import ProgressEvent


_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CadAssetContext:
    organization_id: UUID
    space_id: UUID
    document_id: UUID
    run_id: UUID


async def register_cad_source(
    *,
    organization_id: UUID,
    space_id: UUID,
    user_id: UUID,
    source_path: Path,
    filename: str,
    session: AsyncSession,
    storage: ObjectStorage,
) -> tuple[CadAssetContext, CadAssetResponse]:
    result = await CadAssetService(
        CadAssetRepository(session), storage
    ).register_source(
        organization_id=organization_id,
        space_id=space_id,
        user_id=user_id,
        source_path=source_path,
        filename=filename,
    )
    context = CadAssetContext(
        organization_id=organization_id,
        space_id=space_id,
        document_id=result.document.id,
        run_id=result.run.id,
    )
    return context, CadAssetResponse.from_result(result)


async def analyze_and_archive_cad(
    *,
    context: CadAssetContext,
    source_path: Path,
    storage: ObjectStorage,
    session_factory: DatabaseSessionFactory,
    on_progress: Callable[[ProgressEvent], None],
) -> tuple[SteelCadReport, CadAssetResponse]:
    try:
        on_progress(ProgressEvent(
            stage="cad_parsing",
            detail="正在转换并解析 DWG/DXF 图纸",
            percent=12,
        ))
        report = await CadAdapter().analyze(source_path, source_path.parent)
        on_progress(ProgressEvent(
            stage="cad_archiving",
            detail="正在归档来源文件和分析产物",
            percent=88,
        ))
        async with session_factory() as session:
            result = await CadAssetService(
                CadAssetRepository(session), storage
            ).archive_analysis(
                organization_id=context.organization_id,
                space_id=context.space_id,
                document_id=context.document_id,
                run_id=context.run_id,
                report=report,
                artifact_dir=source_path.parent / "cad-output",
            )
        return report, CadAssetResponse.from_result(result)
    finally:
        try:
            shutil.rmtree(source_path.parent)
        except FileNotFoundError:
            pass
        except OSError:
            _LOG.exception("CAD 临时任务目录清理失败：%s", source_path.parent)


async def mark_cad_failed(
    context: CadAssetContext,
    message: str,
    storage: ObjectStorage,
    session_factory: DatabaseSessionFactory,
) -> None:
    async with session_factory() as session:
        await CadAssetService(CadAssetRepository(session), storage).mark_failed(
            context.document_id, context.run_id, message
        )


__all__ = [
    "CadAssetContext",
    "analyze_and_archive_cad",
    "mark_cad_failed",
    "register_cad_source",
]
