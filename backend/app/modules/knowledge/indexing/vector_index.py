"""把 PostgreSQL 的知识切片批量写入 Qdrant 向量索引。"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

from fastembed import TextEmbedding
from pydantic import BaseModel, ConfigDict, Field
from qdrant_client import QdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.modules.knowledge.logging_setup import configure_logger


LOGGER_NAME = "docpilot.knowledge.vector_index"
COLLECTION_NAME = "docpilot_knowledge_chunks_v1"
EMBEDDING_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
VECTOR_SIZE = 512

SOURCE_QUERY = (
    "SELECT id, source_sha256, chunk_count FROM knowledge_sources "
    "WHERE status = 'ready' ORDER BY created_at"
)
CHUNK_QUERY = (
    "SELECT chunk_id, source_sha256, block_type, content_role, reuse_policy, "
    "requirement_kind, section_path, locator, normalized_text "
    "FROM knowledge_chunks "
    "WHERE source_id = :source_id AND is_navigation = false "
    "ORDER BY element_start_index"
)


class IndexArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    log_file: Path
    qdrant_url: str = Field(min_length=1)
    batch_size: int = Field(ge=1, le=512)


class ChunkRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    block_type: str = Field(min_length=1)
    content_role: str = Field(min_length=1)
    reuse_policy: str = Field(min_length=1)
    requirement_kind: str = Field(min_length=1)
    section_path: tuple[str, ...] = Field(min_length=1)
    locator: str = Field(min_length=1)
    normalized_text: str = Field(min_length=1)


class SourceChunks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    declared_chunk_count: int = Field(ge=0)
    rows: tuple[ChunkRow, ...] = Field(min_length=1)


class IndexReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: str
    source_count: int = Field(ge=0)
    declared_chunk_count: int = Field(ge=0)
    indexed_points: int = Field(ge=0)
    skipped_navigation: int = Field(ge=0)
    collection_count: int = Field(ge=0)


def to_point_id(chunk_id: str) -> str:
    """把 64 位十六进制 chunk_id 确定性映射为 Qdrant 要求的 UUID。"""
    return str(uuid.UUID(hex=chunk_id[:32]))


def to_payload(chunk: ChunkRow) -> dict[str, object]:
    """Qdrant 只保存定位与过滤字段，原文始终以 PostgreSQL 为事实源。"""
    return {
        "chunk_id": chunk.chunk_id,
        "source_sha256": chunk.source_sha256,
        "block_type": chunk.block_type,
        "content_role": chunk.content_role,
        "reuse_policy": chunk.reuse_policy,
        "requirement_kind": chunk.requirement_kind,
        "section_path": list(chunk.section_path),
        "locator": chunk.locator,
    }


async def load_source_chunks() -> tuple[SourceChunks, ...]:
    """加载全部就绪知识源。知识库天然是多文档的，索引必须覆盖所有源。"""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("缺少 DATABASE_URL")
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            sources = await connection.execute(text(SOURCE_QUERY))
            source_rows = sources.all()
            if not source_rows:
                raise ValueError("knowledge_sources 没有 ready 状态的知识源")

            loaded: list[SourceChunks] = []
            for source_row in source_rows:
                result = await connection.execute(
                    text(CHUNK_QUERY), {"source_id": source_row.id}
                )
                rows = tuple(ChunkRow.model_validate(row._mapping) for row in result)
                if not rows:
                    continue
                loaded.append(
                    SourceChunks(
                        source_sha256=source_row.source_sha256,
                        declared_chunk_count=source_row.chunk_count,
                        rows=rows,
                    )
                )
            if not loaded:
                raise ValueError("所有知识源都没有可索引的切片")
            return tuple(loaded)
    finally:
        await engine.dispose()


def iter_point_batches(
    chunks: tuple[ChunkRow, ...],
    model: TextEmbedding,
    batch_size: int,
) -> Iterator[list[PointStruct]]:
    """按批产出向量点，向量与切片按顺序严格一一对应。"""
    vectors = model.embed([chunk.normalized_text for chunk in chunks], batch_size=batch_size)
    batch: list[PointStruct] = []
    for chunk, vector in zip(chunks, vectors, strict=True):
        values = [float(value) for value in vector]
        if len(values) != VECTOR_SIZE:
            raise ValueError(
                f"切片 {chunk.chunk_id} 的向量维度是 {len(values)}，不是 {VECTOR_SIZE}"
            )
        batch.append(
            PointStruct(id=to_point_id(chunk.chunk_id), vector=values, payload=to_payload(chunk))
        )
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def replace_source_points(
    client: QdrantClient,
    source_chunks: SourceChunks,
    batch_size: int,
    logger: logging.Logger,
) -> int:
    """重建该知识源的全部向量点，重复执行结果一致。"""
    client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=FilterSelector(
            filter=Filter(
                must=[
                    FieldCondition(
                        key="source_sha256",
                        match=MatchValue(value=source_chunks.source_sha256),
                    )
                ]
            )
        ),
        wait=True,
    )
    logger.info("已清除同版本旧向量点，开始写入 %d 个切片", len(source_chunks.rows))

    model = TextEmbedding(model_name=EMBEDDING_MODEL_NAME)
    written = 0
    for batch in iter_point_batches(source_chunks.rows, model, batch_size):
        client.upsert(collection_name=COLLECTION_NAME, points=batch, wait=True)
        written += len(batch)
        logger.info("已写入 %d/%d", written, len(source_chunks.rows))
    return written


def verify_alignment(
    client: QdrantClient,
    chunks: tuple[ChunkRow, ...],
    logger: logging.Logger,
) -> None:
    """抽查首尾切片，确认 Qdrant point 与 PostgreSQL chunk_id 对齐。"""
    samples = (*chunks[:3], *chunks[-3:])
    records = client.retrieve(
        collection_name=COLLECTION_NAME,
        ids=[to_point_id(chunk.chunk_id) for chunk in samples],
        with_payload=True,
    )
    found = {record.id: record for record in records}
    for chunk in samples:
        record = found.get(to_point_id(chunk.chunk_id))
        if record is None:
            raise ValueError(f"切片 {chunk.chunk_id} 在 Qdrant 中不存在")
        payload = record.payload or {}
        if payload.get("chunk_id") != chunk.chunk_id:
            raise ValueError(
                f"point {record.id} 的 chunk_id 是 {payload.get('chunk_id')}，"
                f"与 PostgreSQL 的 {chunk.chunk_id} 不一致"
            )
    logger.info("已抽查 %d 个切片，chunk_id 全部对齐", len(samples))


def build_index(arguments: IndexArguments, logger: logging.Logger) -> IndexReport:
    sources = asyncio.run(load_source_chunks())
    logger.info("待索引知识源共 %d 个", len(sources))

    client = QdrantClient(url=arguments.qdrant_url)
    total_written = 0
    total_declared = 0
    total_skipped = 0
    try:
        for source_chunks in sources:
            skipped = source_chunks.declared_chunk_count - len(source_chunks.rows)
            logger.info(
                "知识源 %s：声明 %d 个切片，本次索引 %d 个，跳过导航块 %d 个",
                source_chunks.source_sha256,
                source_chunks.declared_chunk_count,
                len(source_chunks.rows),
                skipped,
            )
            written = replace_source_points(
                client, source_chunks, arguments.batch_size, logger
            )
            if written != len(source_chunks.rows):
                raise ValueError(
                    f"写入数量 {written} 与切片数量 {len(source_chunks.rows)} 不一致"
                )
            verify_alignment(client, source_chunks.rows, logger)
            total_written += written
            total_declared += source_chunks.declared_chunk_count
            total_skipped += skipped
        collection_count = client.count(collection_name=COLLECTION_NAME, exact=True).count
    finally:
        client.close()

    return IndexReport(
        status="passed",
        source_count=len(sources),
        declared_chunk_count=total_declared,
        indexed_points=total_written,
        skipped_navigation=total_skipped,
        collection_count=collection_count,
    )


def parse_arguments() -> IndexArguments:
    parser = argparse.ArgumentParser(description="构建知识切片的 Qdrant 向量索引")
    parser.add_argument("--log-file", type=Path, required=True)
    parser.add_argument("--qdrant-url", type=str, required=True)
    parser.add_argument("--batch-size", type=int, default=64)
    values = parser.parse_args()
    return IndexArguments(
        log_file=values.log_file,
        qdrant_url=values.qdrant_url,
        batch_size=values.batch_size,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(LOGGER_NAME, arguments.log_file)
    logger.info("开始构建 Qdrant 向量索引")
    try:
        report = build_index(arguments, logger)
    except Exception:
        logger.exception("向量索引构建失败")
        return 1
    logger.info("向量索引构建完成，集合内共 %d 个点", report.collection_count)
    print(json.dumps(report.model_dump(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
