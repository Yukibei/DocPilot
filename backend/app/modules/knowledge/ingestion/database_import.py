"""把已核验的知识切片快照单事务导入 PostgreSQL。"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.modules.knowledge.ingestion.chunk_models import (
    ParagraphChunkCandidate,
    TableChunkCandidate,
)
from app.modules.knowledge.ingestion.database_statements import (
    ChunkInsertParameters,
    COUNT_CHUNKS_SQL,
    COUNT_MEDIA_SQL,
    DELETE_CHUNKS_SQL,
    DELETE_MEDIA_SQL,
    INSERT_CHUNK_SQL,
    INSERT_MEDIA_SQL,
    MARK_READY_SQL,
    MediaInsertParameters,
    SourceIdParameters,
    SourceUpsertParameters,
    UPSERT_SOURCE_SQL,
)
from app.modules.knowledge.ingestion.manifest import (
    KnowledgeManifest,
    ManifestArguments,
    build_manifest,
    read_tagged,
)
from app.modules.knowledge.ingestion.tagging import TaggedChunkRecord
from app.modules.knowledge.ingestion.media import ExtractedMedia


LOGGER_NAME = "docpilot.knowledge.database_import"


class ImportArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Path
    chunks: Path
    tagged: Path
    manifest: Path
    log_file: Path


class ImportResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: UUID
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    imported_count: int = Field(ge=0)
    media_count: int = Field(ge=0)


def configure_logger(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in logger.handlers:
        handler.close()
    logger.handlers.clear()
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def validate_import_files(
    arguments: ImportArguments,
) -> tuple[KnowledgeManifest, tuple[TaggedChunkRecord, ...]]:
    stored_manifest = KnowledgeManifest.model_validate_json(
        arguments.manifest.read_text(encoding="utf-8")
    )
    rebuilt_manifest = build_manifest(
        ManifestArguments(
            source=arguments.source,
            chunks=arguments.chunks,
            tagged=arguments.tagged,
            output=arguments.manifest,
            log_file=arguments.log_file,
        )
    )
    if stored_manifest != rebuilt_manifest:
        raise ValueError("当前源文件或快照与知识源 Manifest 不一致")
    records = read_tagged(arguments.tagged)
    if len(records) != stored_manifest.tagged_count:
        raise ValueError("带标签切片数量与 Manifest 不一致")
    return stored_manifest, records


def chunk_parameters(
    record: TaggedChunkRecord,
    source_id: UUID,
) -> ChunkInsertParameters:
    chunk = record.chunk
    paragraph_start: int | None = None
    paragraph_end: int | None = None
    table_index: int | None = None
    header_row_index: int | None = None
    row_start: int | None = None
    row_end: int | None = None
    if isinstance(chunk, ParagraphChunkCandidate):
        paragraph_start = chunk.paragraph_start
        paragraph_end = chunk.paragraph_end
    elif isinstance(chunk, TableChunkCandidate):
        table_index = chunk.table_index
        header_row_index = chunk.header_row_index
        row_start = chunk.row_start
        row_end = chunk.row_end
    else:
        raise TypeError(f"未知切片类型：{type(chunk)!r}")
    return ChunkInsertParameters(
        chunk_id=chunk.chunk_id,
        source_id=source_id,
        source_sha256=chunk.normalized_source_sha256,
        block_type=chunk.block_type.value,
        content_role=record.content_role,
        reuse_policy=record.reuse_policy,
        requirement_kind=record.requirement_kind,
        section_path=list(record.section_path),
        locator=record.locator,
        element_start_index=chunk.element_start_index,
        element_end_index=chunk.element_end_index,
        paragraph_start=paragraph_start,
        paragraph_end=paragraph_end,
        table_index=table_index,
        header_row_index=header_row_index,
        row_start=row_start,
        row_end=row_end,
        raw_text=chunk.raw_text,
        normalized_text=chunk.normalized_text,
        content_hash=chunk.content_hash,
        is_navigation=chunk.is_navigation,
        is_oversized=chunk.is_oversized,
    )


def media_parameters(media: ExtractedMedia, source_id: UUID) -> MediaInsertParameters:
    return MediaInsertParameters(
        media_id=media.media_id,
        source_id=source_id,
        source_sha256=media.source_sha256,
        element_index=media.element_index,
        section_path=list(media.section_path),
        locator=media.locator,
        relationship_id=media.relationship_id,
        relationship_type=media.relationship_type,
        target_name=media.target_name,
        media_kind=media.media_kind,
        content_type=media.content_type,
        object_key=media.object_key,
        content_sha256=media.content_sha256,
        byte_size=media.byte_size,
        context_text=media.context_text,
        extracted_text=media.extracted_text,
        index_text=media.index_text,
        ocr_confidence=media.ocr_confidence,
        status=media.status,
    )


async def import_records(
    connection: AsyncConnection,
    manifest: KnowledgeManifest,
    records: tuple[TaggedChunkRecord, ...],
    media_records: tuple[ExtractedMedia, ...] = (),
) -> ImportResult:
    result = await connection.execute(
        UPSERT_SOURCE_SQL,
        SourceUpsertParameters(
            source_filename=manifest.normalized_filename,
            source_sha256=manifest.normalized_source_sha256,
            chunk_snapshot_sha256=manifest.chunk_snapshot_sha256,
            tagged_snapshot_sha256=manifest.tagged_snapshot_sha256,
            chunk_count=manifest.chunk_count,
        ),
    )
    source_id = cast(UUID, result.scalar_one())
    source_parameter = SourceIdParameters(source_id=source_id)
    await connection.execute(DELETE_CHUNKS_SQL, source_parameter)
    await connection.execute(DELETE_MEDIA_SQL, source_parameter)
    parameters = tuple(chunk_parameters(record, source_id) for record in records)
    await connection.execute(INSERT_CHUNK_SQL, parameters)
    media_parameters_batch = tuple(
        media_parameters(media, source_id) for media in media_records
    )
    if media_parameters_batch:
        await connection.execute(INSERT_MEDIA_SQL, media_parameters_batch)
    count_result = await connection.execute(COUNT_CHUNKS_SQL, source_parameter)
    imported_count = cast(int, count_result.scalar_one())
    if imported_count != manifest.chunk_count:
        raise ValueError(
            f"数据库切片数量不一致：期望 {manifest.chunk_count}，实际 {imported_count}"
        )
    media_count_result = await connection.execute(COUNT_MEDIA_SQL, source_parameter)
    media_count = cast(int, media_count_result.scalar_one())
    if media_count != len(media_records):
        raise ValueError(
            f"数据库媒体数量不一致：期望 {len(media_records)}，实际 {media_count}"
        )
    await connection.execute(MARK_READY_SQL, source_parameter)
    return ImportResult(
        source_id=source_id,
        source_sha256=manifest.normalized_source_sha256,
        imported_count=imported_count,
        media_count=media_count,
    )


async def run_import(
    arguments: ImportArguments,
    media_records: tuple[ExtractedMedia, ...] = (),
) -> ImportResult:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("缺少 DATABASE_URL")
    manifest, records = validate_import_files(arguments)
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            return await import_records(connection, manifest, records, media_records)
    finally:
        await engine.dispose()


def parse_arguments() -> ImportArguments:
    parser = argparse.ArgumentParser(description="受控导入知识切片")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--chunks", type=Path, required=True)
    parser.add_argument("--tagged", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--log-file", type=Path, required=True)
    values = parser.parse_args()
    return ImportArguments(
        source=values.source,
        chunks=values.chunks,
        tagged=values.tagged,
        manifest=values.manifest,
        log_file=values.log_file,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(arguments.log_file)
    logger.info("开始校验 Manifest 并导入 PostgreSQL")
    try:
        result = asyncio.run(run_import(arguments))
    except Exception:
        logger.exception("知识切片导入失败，事务已回滚")
        return 1
    logger.info(
        "导入完成：source_id=%s，切片=%d，源文件SHA-256=%s",
        result.source_id,
        result.imported_count,
        result.source_sha256,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
