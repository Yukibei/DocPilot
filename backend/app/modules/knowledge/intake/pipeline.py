"""知识文档入库流水线：格式归一 → 清洗切片 → 打标签 → 清单 → 入库 → 建索引。

各阶段沿用既有 ingestion 模块，本文件只做编排与进度上报，不重复实现任何解析逻辑。
"""
from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.infrastructure.storage.factory import create_object_storage
from app.infrastructure.storage.port import ObjectStorage
from app.modules.knowledge.contracts import QDRANT_URL, ProgressEvent
from app.modules.knowledge.indexing.media_index import (
    MediaIndexArguments,
    build_media_index,
)
from app.modules.knowledge.indexing.vector_index import (
    IndexArguments,
    build_index,
)
from app.modules.knowledge.ingestion.cleaner import clean_source_document
from app.modules.knowledge.ingestion.database_import import ImportArguments, run_import
from app.modules.knowledge.ingestion.manifest import ManifestArguments, build_manifest
from app.modules.knowledge.ingestion.snapshot import SnapshotArguments, write_snapshot
from app.modules.knowledge.ingestion.source_reader import read_standard_docx
from app.modules.knowledge.ingestion.media import (
    extract_document_media,
    upload_extracted_media,
)
from app.modules.knowledge.intake.document_analysis import DocumentAnalysis, analyze_document
from app.modules.knowledge.ingestion.tagging import TaggingArguments, write_tagged_snapshot
from app.modules.knowledge.intake.document_format import (
    convert_image_to_docx,
    convert_to_docx,
    detect_format,
)


ProgressSink = Callable[[ProgressEvent], None]


class IngestionReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_filename: str
    normalized_filename: str
    chunk_count: int = Field(ge=0)
    tagged_count: int = Field(ge=0)
    indexed_points: int = Field(ge=0)
    collection_count: int = Field(ge=0)
    media_count: int = Field(default=0, ge=0)
    media_indexed_points: int = Field(default=0, ge=0)
    media_collection_count: int = Field(default=0, ge=0)
    analysis: DocumentAnalysis


def _ensure_database_url() -> None:
    """入库与索引模块以 DATABASE_URL 环境变量为准，API 进程需要补齐这项配置。"""
    if not os.getenv("DATABASE_URL"):
        os.environ["DATABASE_URL"] = settings.database_url


async def ingest_document(
    source_path: Path,
    workspace: Path,
    logger: logging.Logger,
    on_progress: ProgressSink | None = None,
    storage: ObjectStorage | None = None,
) -> IngestionReport:
    def emit(stage: str, detail: str, percent: int) -> None:
        logger.info(detail)
        if on_progress is not None:
            on_progress(ProgressEvent(stage=stage, detail=detail, percent=percent))

    _ensure_database_url()
    workspace.mkdir(parents=True, exist_ok=True)
    log_file = workspace / "ingestion.log"

    emit("converting", f"正在检查文档格式：{source_path.name}", 5)
    file_format = detect_format(source_path)
    if file_format == "unknown":
        raise ValueError("无法识别的文档格式，仅支持 Word 或图片文档")
    if file_format == "doc":
        emit("converting", "检测到旧版 Word 二进制格式，正在转换为标准 DOCX", 10)
        normalized = await asyncio.to_thread(convert_to_docx, source_path, workspace)
    elif file_format == "image":
        emit("converting", "检测到图片文档，正在归一为可检索 DOCX", 10)
        normalized = await asyncio.to_thread(
            convert_image_to_docx,
            source_path,
            workspace,
        )
    else:
        normalized = source_path

    chunks_path = workspace / "chunks.jsonl"
    tagged_path = workspace / "tagged.jsonl"
    manifest_path = workspace / "manifest.json"

    emit("cleaning", "正在去除空白、控制字符和目录冗余信息", 20)
    source_document = await asyncio.to_thread(read_standard_docx, normalized)
    cleaned_document = await asyncio.to_thread(
        clean_source_document, source_document
    )

    emit("media", "正在提取文档内嵌图片并执行 OCR", 26)
    media_records = await asyncio.to_thread(
        extract_document_media,
        normalized,
        source_document,
        workspace,
    )

    emit("classifying", "正在识别文档类型、章节层级和工程特征", 32)
    analysis = await asyncio.to_thread(
        analyze_document, source_document, cleaned_document
    )

    emit("parsing", "正在生成章节索引并切片文档", 40)
    await asyncio.to_thread(
        write_snapshot,
        SnapshotArguments(source=normalized, output=chunks_path, log_file=log_file),
        cleaned_document,
    )

    emit("entities", f"已识别 {len(analysis.entities)} 类工程实体，正在登记来源", 48)
    emit("tagging", "正在按内容角色与复用策略打标签", 56)
    tagging = await asyncio.to_thread(
        write_tagged_snapshot,
        TaggingArguments(
            source_snapshot=chunks_path, output=tagged_path, log_file=log_file
        ),
    )

    emit("manifest", "正在生成知识源清单和质量报告", 64)
    manifest = await asyncio.to_thread(
        build_manifest,
        ManifestArguments(
            source=normalized,
            chunks=chunks_path,
            tagged=tagged_path,
            output=manifest_path,
            log_file=log_file,
        ),
    )
    # build_manifest 只构造对象，落盘由调用方负责（CLI 里同样如此）
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

    emit("quality", f"质量校验完成：{analysis.quality.status}", 70)
    emit("storing_media", f"正在保存 {len(media_records)} 个媒体对象", 74)
    active_storage = storage or create_object_storage(settings)
    owns_storage = storage is None
    uploaded_keys: tuple[str, ...] = ()
    try:
        uploaded_keys = await upload_extracted_media(active_storage, media_records)
        emit("importing", "正在单事务导入 PostgreSQL", 79)
        import_result = await run_import(
            ImportArguments(
                source=normalized,
                chunks=chunks_path,
                tagged=tagged_path,
                manifest=manifest_path,
                log_file=log_file,
            ),
            media_records,
        )
    except Exception:
        for object_key in uploaded_keys:
            await active_storage.delete_object(object_key)
        if owns_storage:
            await active_storage.close()
        raise
    if owns_storage:
        await active_storage.close()

    emit("indexing", "正在重建文本与图片上下文向量索引", 88)
    index_report = await asyncio.to_thread(
        build_index,
        IndexArguments(log_file=log_file, qdrant_url=QDRANT_URL, batch_size=64),
        logger,
    )
    media_index_report = await asyncio.to_thread(
        build_media_index,
        MediaIndexArguments(qdrant_url=QDRANT_URL, batch_size=64),
    )

    emit(
        "done",
        f"入库完成：新增切片 {import_result.imported_count} 个，"
        f"媒体 {import_result.media_count} 个",
        100,
    )
    return IngestionReport(
        source_filename=source_path.name,
        normalized_filename=normalized.name,
        chunk_count=import_result.imported_count,
        tagged_count=tagging.record_count,
        indexed_points=index_report.indexed_points,
        collection_count=index_report.collection_count,
        media_count=import_result.media_count,
        media_indexed_points=media_index_report.indexed_points,
        media_collection_count=media_index_report.collection_count,
        analysis=analysis,
    )
