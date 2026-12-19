"""结构化解析报告与辅助 Word 产物的后台生成、上传与失败补偿。"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import tempfile
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.storage.keys import tender_artifact_key
from app.infrastructure.storage.port import ObjectStorage
from app.modules.tasks.payloads import TenderGeneratePayload, TenderGenerateResult
from app.modules.tenders.domain.status import TenderArtifactType
from app.modules.tenders.activity import TenderEventType, TenderTaskReporter
from app.modules.tenders.generation import build_all_documents
from app.modules.tenders.generation.assembler import assemble_generation_context
from app.modules.tenders.persistence.artifacts import TenderArtifactRepository
from app.modules.tenders.services.source.normalizer import normalize_source, source_suffix

_LOG = logging.getLogger(__name__)
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_ARTIFACT_TYPES = (
    TenderArtifactType.MUST_CLAUSES_DOCX,
    TenderArtifactType.CHAPTER_THREE_DOCX,
    TenderArtifactType.BID_DRAFT_DOCX,
)


def _download(storage: ObjectStorage, key: str, path: Path) -> None:
    with path.open("wb") as stream:
        for chunk in storage.iter_object(key):
            stream.write(chunk)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def execute_tender_generation(
    payload: TenderGeneratePayload,
    organization_id: UUID,
    session: AsyncSession,
    storage: ObjectStorage,
    reporter: TenderTaskReporter,
) -> TenderGenerateResult:
    repository = TenderArtifactRepository(session)
    source = await repository.generation_source(
        organization_id, payload.project_id, lock=True
    )
    if source is None:
        raise ValueError("招标处理项目不存在")
    if source.project.analysis_revision != payload.analysis_revision:
        raise ValueError("分析版本已变化，请重新提交生成任务")
    context = assemble_generation_context(source)
    await reporter.emit(
        stage="assembling_context",
        progress=5,
        title="已装配人工确认后的生成上下文",
        event_type=TenderEventType.STATUS,
        detail=(
            f"章节 {len(source.chapters)} 个；条款 {len(source.clauses)} 条；"
            f"事实 {len(source.facts)} 项"
        ),
    )
    version = await repository.next_version(payload.project_id, _ARTIFACT_TYPES)
    await repository.mark_generating(source.project)
    await reporter.emit(
        stage="downloading_source",
        progress=10,
        title="准备读取源文件并构建解析成果",
    )

    uploaded_keys: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="docpilot-tender-generate-") as directory:
            root = Path(directory)
            source_input = root / f"source{source_suffix(source.project.original_filename)}"
            source_pdf = root / "source-normalized.pdf"
            output_dir = root / "output"
            render_dir = root / "chapter-three-pages"
            await asyncio.to_thread(
                _download, storage, source.project.source_storage_key, source_input
            )
            await asyncio.to_thread(normalize_source, source_input, source_pdf)
            await reporter.emit(
                stage="building_documents",
                progress=22,
                title="源文件页面已就绪，开始编排 Word 文档",
            )
            documents = await asyncio.to_thread(
                build_all_documents, context, source_pdf, output_dir, render_dir
            )
            await reporter.emit(
                stage="uploading_documents",
                progress=62,
                title="解析报告及辅助 Word 已构建，正在写入对象存储",
                item_count=len(documents),
            )
            artifact_data: list[tuple[TenderArtifactType, str, Path, str, int]] = []
            for document in documents:
                path = Path(document.path)
                artifact_type = TenderArtifactType(document.artifact_type)
                storage_key = tender_artifact_key(
                    organization_id,
                    source.project.space_id,
                    payload.project_id,
                    artifact_type.value,
                    version,
                    "docx",
                )
                digest = await asyncio.to_thread(_sha256, path)
                await storage.upload_file(storage_key, path, _DOCX_MIME)
                uploaded_keys.append(storage_key)
                artifact_data.append(
                    (artifact_type, document.filename, path, digest, path.stat().st_size)
                )
                await reporter.emit(
                    stage="uploading_documents",
                    progress=68 + len(artifact_data) * 8,
                    title=f"已生成并上传：{document.filename}",
                    event_type=TenderEventType.ARTIFACT,
                    detail=f"SHA-256：{digest}",
                    item_count=len(artifact_data),
                )

            locked = await repository.generation_source(
                organization_id, payload.project_id, lock=True
            )
            if locked is None or locked.project.analysis_revision != payload.analysis_revision:
                raise ValueError("生成期间分析版本发生变化，产物已废弃")
            artifacts = []
            for index, item in enumerate(artifact_data):
                artifact_type, filename, _, digest, size_bytes = item
                artifacts.append(await repository.add_artifact(
                    project_id=payload.project_id,
                    artifact_type=artifact_type,
                    version=version,
                    storage_key=uploaded_keys[index],
                    filename=filename,
                    content_type=_DOCX_MIME,
                    size_bytes=size_bytes,
                    sha256=digest,
                ))
            await repository.mark_succeeded(locked.project)
            await reporter.emit(
                stage="documents_ready",
                progress=98,
                title="结构化解析报告已生成，可进入文档校验",
                event_type=TenderEventType.ASSISTANT,
                item_count=len(artifacts),
            )
            return TenderGenerateResult(
                project_id=payload.project_id,
                version_number=version,
                artifact_ids=tuple(item.id for item in artifacts),
            )
    except BaseException as exc:
        await session.rollback()
        for key in uploaded_keys:
            try:
                await storage.delete_object(key)
            except BaseException:
                _LOG.exception("生成产物补偿删除失败：key=%s", key)
        failed = await repository.generation_source(
            organization_id, payload.project_id, lock=True
        )
        if failed is not None:
            await repository.mark_failed(
                failed.project, str(exc).strip() or "招标 Word 生成失败"
            )
            await session.commit()
        try:
            await reporter.emit(
                stage="generation_failed",
                progress=99,
                title="Word 生成失败",
                event_type=TenderEventType.ERROR,
                detail=str(exc).strip() or "招标 Word 生成失败",
            )
        except BaseException:
            _LOG.exception("生成失败事件写入失败")
        raise


__all__ = ["execute_tender_generation"]
