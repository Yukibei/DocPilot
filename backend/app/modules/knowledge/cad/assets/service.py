"""CAD 来源文件注册与分析产物归档。"""
from __future__ import annotations

import hashlib
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from app.infrastructure.storage.keys import cad_artifact_key, cad_source_key
from app.infrastructure.storage.port import ObjectStorage
from app.modules.knowledge.cad.assets.repository import (
    CadArtifactRecord,
    CadAssetRepository,
    CadAssetResult,
)
from app.modules.knowledge.cad.contracts import SteelCadReport


@dataclass(frozen=True, slots=True)
class ArtifactDefinition:
    artifact_type: str
    filename: str
    download_name: str
    content_type: str


ARTIFACTS = (
    ArtifactDefinition("structured_report", "steel_result.json", "钢结构解析结果.json", "application/json"),
    ArtifactDefinition("member_inventory", "steel_members.csv", "逻辑构件清单.csv", "text/csv"),
    ArtifactDefinition("member_annotations", "steel_member_annotations.csv", "构件人工标注模板.csv", "text/csv"),
    ArtifactDefinition("axis_annotations", "steel_axis_annotations.csv", "轴网人工标注模板.csv", "text/csv"),
)


class CadAssetService:
    def __init__(self, repository: CadAssetRepository, storage: ObjectStorage) -> None:
        self._repository = repository
        self._storage = storage

    async def register_source(
        self,
        *,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        source_path: Path,
        filename: str,
    ) -> CadAssetResult:
        document_id = uuid4()
        run_id = uuid4()
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        storage_key = cad_source_key(
            organization_id, space_id, document_id, 1, source_path.suffix
        )
        try:
            await self._storage.upload_file(storage_key, source_path, content_type)
            result = await self._repository.create_processing(
                document_id=document_id,
                run_id=run_id,
                organization_id=organization_id,
                space_id=space_id,
                user_id=user_id,
                filename=filename,
                content_type=content_type,
                storage_key=storage_key,
                size_bytes=source_path.stat().st_size,
                sha256=_sha256(source_path),
            )
            await self._repository.commit()
            await self._repository.refresh_result(result)
            return result
        except BaseException:
            await self._repository.rollback()
            await self._storage.delete_object(storage_key)
            raise

    async def archive_analysis(
        self,
        *,
        organization_id: UUID,
        space_id: UUID,
        document_id: UUID,
        run_id: UUID,
        report: SteelCadReport,
        artifact_dir: Path,
    ) -> CadAssetResult:
        uploaded_keys: list[str] = []
        records: list[CadArtifactRecord] = []
        try:
            for definition in ARTIFACTS:
                path = artifact_dir / definition.filename
                if not path.is_file():
                    raise RuntimeError(f"CAD 产物缺失：{definition.filename}")
                key = cad_artifact_key(
                    organization_id,
                    space_id,
                    document_id,
                    1,
                    definition.artifact_type,
                    path.suffix,
                )
                await self._storage.upload_file(key, path, definition.content_type)
                uploaded_keys.append(key)
                records.append(CadArtifactRecord(
                    artifact_type=definition.artifact_type,
                    filename=definition.download_name,
                    content_type=definition.content_type,
                    size_bytes=path.stat().st_size,
                    sha256=_sha256(path),
                    storage_key=key,
                ))
            result = await self._repository.mark_ready(
                document_id,
                run_id,
                report,
                records[0].storage_key,
                _review_required_count(report),
                tuple(records),
            )
            await self._repository.commit()
            await self._repository.refresh_result(result)
            return result
        except BaseException:
            await self._repository.rollback()
            for key in uploaded_keys:
                await self._storage.delete_object(key)
            raise

    async def mark_failed(self, document_id: UUID, run_id: UUID, message: str) -> None:
        await self._repository.mark_failed(document_id, run_id, message)
        await self._repository.commit()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _review_required_count(report: SteelCadReport) -> int:
    unlabeled_axes = sum(axis.label is None for axis in report.axes)
    uncertain_members = sum(
        member.member_type == "unknown" or member.confidence < 0.75
        for member in report.members
    )
    return len(report.warnings) + unlabeled_axes + uncertain_members


__all__ = ["CadAssetService"]
