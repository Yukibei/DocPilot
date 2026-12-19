"""招标分析后台任务执行器。"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import tempfile
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.storage.keys import tender_snapshot_key
from app.infrastructure.storage.port import ObjectStorage
from app.modules.tasks.payloads import TenderAnalyzePayload, TenderAnalyzeResult
from app.modules.tenders.activity import TenderEventType, TenderTaskReporter
from app.modules.tenders.persistence.analysis_repository import TenderAnalysisRepository
from app.modules.tenders.services.analysis import build_analysis_snapshot
from app.modules.tenders.services.pdf_parser import parse_pdf
from app.modules.tenders.services.source.normalizer import normalize_source, source_suffix
from app.modules.source_processing.ocr import recognize_image, render_pdf_page

_LOG = logging.getLogger(__name__)


def _download(storage: ObjectStorage, key: str, path: Path) -> None:
    with path.open("wb") as stream:
        for chunk in storage.iter_object(key):
            stream.write(chunk)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


async def execute_tender_analysis(
    payload: TenderAnalyzePayload,
    organization_id: UUID,
    session: AsyncSession,
    storage: ObjectStorage,
    reporter: TenderTaskReporter,
) -> TenderAnalyzeResult:
    repository = TenderAnalysisRepository(session)
    project = await repository.project_for_analysis(organization_id, payload.project_id)
    if project is None:
        raise ValueError("招标处理项目不存在")
    await repository.mark_extracting(project)
    revision = project.analysis_revision + 1
    source_key = project.source_storage_key
    source_sha256 = project.source_sha256
    space_id = project.space_id
    await reporter.emit(
        stage="preparing_source",
        progress=5,
        title="已建立解析任务上下文",
        event_type=TenderEventType.STATUS,
        detail=f"源文件：{project.original_filename}",
    )

    snapshot_key = tender_snapshot_key(
        organization_id, space_id, payload.project_id, revision
    )
    snapshot_uploaded = False
    try:
        with tempfile.TemporaryDirectory(prefix="docpilot-tender-") as directory:
            root = Path(directory)
            source_path = root / f"source{source_suffix(project.original_filename)}"
            normalized_pdf = root / "source-normalized.pdf"
            snapshot_path = Path(directory) / "snapshot.json"
            await reporter.emit(
                stage="downloading_source",
                progress=8,
                title="正在从对象存储读取源文件",
            )
            await asyncio.to_thread(_download, storage, source_key, source_path)
            digest = _sha256(source_path)
            if digest != source_sha256:
                raise ValueError("源文件哈希与项目记录不一致")
            await asyncio.to_thread(normalize_source, source_path, normalized_pdf)
            await reporter.emit(
                stage="extracting_pages",
                progress=15,
                title="源文件已规范化，开始逐页提取文字",
                detail=f"文件大小：{source_path.stat().st_size} 字节；统一页面：PDF",
            )
            loop = asyncio.get_running_loop()

            def page_progress(current: int, total: int) -> None:
                if current != 1 and current != total and current % 10:
                    return
                progress = min(60, 18 + round(current / total * 42))
                future = asyncio.run_coroutine_threadsafe(
                    reporter.emit(
                        stage="extracting_pages",
                        progress=progress,
                        title=f"已读取第 {current}/{total} 页",
                        page_number=current,
                        item_count=current,
                    ),
                    loop,
                )
                future.result()

            with tempfile.TemporaryDirectory(dir=directory, prefix="ocr-") as ocr_directory:
                ocr_root = Path(ocr_directory)

                def ocr_page(path: Path, page_number: int) -> tuple[str, float]:
                    image = render_pdf_page(path, page_number, ocr_root)
                    return recognize_image(image)

                parsed = await asyncio.to_thread(
                    parse_pdf,
                    normalized_pdf,
                    progress_callback=page_progress,
                    ocr_callback=ocr_page,
                )
            if parsed.ocr_required_pages:
                page_preview = "、".join(str(page) for page in parsed.ocr_required_pages[:12])
                remaining = len(parsed.ocr_required_pages) - 12
                await reporter.emit(
                    stage="ocr_required",
                    progress=65,
                    title=f"检测到 {len(parsed.ocr_required_pages)} 个扫描或图片页面",
                    event_type=TenderEventType.WARNING,
                    detail=(
                        f"第 {page_preview} 页 OCR 未识别出可用文字"
                        f"{'，另有 ' + str(remaining) + ' 页' if remaining > 0 else ''}；需要人工补录。"
                    ),
                    item_count=len(parsed.ocr_required_pages),
                )
            await reporter.emit(
                stage="analyzing_structure",
                progress=68,
                title="页面文本提取完成，正在识别章节与条款",
                detail=(
                    f"共 {len(parsed.pages)} 页，OCR 识别 {len(parsed.ocr_pages)} 页，"
                    f"待人工补录 {len(parsed.ocr_required_pages)} 页"
                ),
                item_count=len(parsed.pages),
            )
            snapshot = await asyncio.to_thread(
                build_analysis_snapshot,
                source_sha256=source_sha256,
                pages=parsed.pages,
            )
            await reporter.emit(
                stage="building_snapshot",
                progress=82,
                title="章节、必须条款和项目事实已抽取",
                detail=(
                    f"章节 {len(snapshot.chapters)} 个；必须条款 {len(snapshot.clauses)} 条；"
                    f"页面 {snapshot.page_count} 页"
                ),
                item_count=len(snapshot.clauses),
            )
            snapshot_path.write_text(
                snapshot.model_dump_json(indent=2), encoding="utf-8"
            )
            await storage.upload_file(snapshot_key, snapshot_path, "application/json")
            snapshot_uploaded = True
            await reporter.emit(
                stage="saving_snapshot",
                progress=92,
                title="分析快照已写入对象存储",
            )

        project = await repository.project_for_analysis(
            organization_id, payload.project_id
        )
        if project is None:
            raise ValueError("招标处理项目在分析过程中被删除")
        await repository.save_snapshot(project, snapshot, snapshot_key)
        await reporter.emit(
            stage="review_required",
            progress=98,
            title="分析完成，等待人工复核",
            event_type=TenderEventType.ASSISTANT,
            detail="第三章和第九章边界、高风险必须条款及项目事实需要人工确认。",
            item_count=len(snapshot.clauses),
        )
        return TenderAnalyzeResult(
            project_id=payload.project_id,
            page_count=snapshot.page_count,
            chapter_count=len(snapshot.chapters),
            clause_count=len(snapshot.clauses),
            ocr_required_pages=parsed.ocr_required_pages,
        )
    except BaseException as exc:
        await session.rollback()
        if snapshot_uploaded:
            try:
                await storage.delete_object(snapshot_key)
            except BaseException:
                _LOG.exception("分析快照补偿删除失败：key=%s", snapshot_key)
        failed_project = await repository.project_for_analysis(
            organization_id, payload.project_id
        )
        if failed_project is not None:
            await repository.mark_failed(
                failed_project, str(exc).strip() or "招标文件分析失败"
            )
            await session.commit()
        try:
            await reporter.emit(
                stage="analysis_failed",
                progress=99,
                title="招标文件分析失败",
                event_type=TenderEventType.ERROR,
                detail=str(exc).strip() or "招标文件分析失败",
            )
        except BaseException:
            _LOG.exception("分析失败事件写入失败")
        raise


__all__ = ["execute_tender_analysis"]
