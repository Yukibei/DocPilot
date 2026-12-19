"""把图片 OCR 与正文上下文写入独立的媒体向量集合。"""
from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Iterator

from fastembed import TextEmbedding
from pydantic import BaseModel, ConfigDict, Field
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
    VectorParams,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.modules.knowledge.contracts import (
    EMBEDDING_MODEL_NAME,
    MEDIA_COLLECTION_NAME,
    VECTOR_SIZE,
)


MEDIA_QUERY = (
    "SELECT media_id, source_sha256, media_kind, section_path, locator, index_text "
    "FROM knowledge_media WHERE status = 'ready' AND index_text <> '' "
    "ORDER BY source_sha256, element_index"
)
SOURCE_QUERY = (
    "SELECT source_sha256 FROM knowledge_sources WHERE status = 'ready' "
    "ORDER BY created_at"
)


class MediaIndexArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    qdrant_url: str = Field(min_length=1)
    batch_size: int = Field(default=64, ge=1, le=512)


class MediaIndexRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    media_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_kind: str = Field(min_length=1)
    section_path: tuple[str, ...] = Field(min_length=1)
    locator: str = Field(min_length=1)
    index_text: str = Field(min_length=1)


class MediaIndexReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_count: int = Field(ge=0)
    indexed_points: int = Field(ge=0)
    collection_count: int = Field(ge=0)


async def load_media_index_data() -> tuple[tuple[str, ...], tuple[MediaIndexRow, ...]]:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("缺少 DATABASE_URL")
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            source_result = await connection.execute(text(SOURCE_QUERY))
            source_sha256s = tuple(row.source_sha256 for row in source_result)
            media_result = await connection.execute(text(MEDIA_QUERY))
            rows = tuple(
                MediaIndexRow.model_validate(row._mapping) for row in media_result
            )
            return source_sha256s, rows
    finally:
        await engine.dispose()


def _point_id(media_id: str) -> str:
    return str(uuid.UUID(hex=media_id[:32]))


def _point_batches(
    rows: tuple[MediaIndexRow, ...],
    model: TextEmbedding,
    batch_size: int,
) -> Iterator[list[PointStruct]]:
    vectors = model.embed([row.index_text for row in rows], batch_size=batch_size)
    batch: list[PointStruct] = []
    for row, vector in zip(rows, vectors, strict=True):
        values = [float(value) for value in vector]
        if len(values) != VECTOR_SIZE:
            raise ValueError(f"媒体 {row.media_id} 的向量维度不是 {VECTOR_SIZE}")
        batch.append(
            PointStruct(
                id=_point_id(row.media_id),
                vector=values,
                payload={
                    "media_id": row.media_id,
                    "source_sha256": row.source_sha256,
                    "media_kind": row.media_kind,
                    "section_path": list(row.section_path),
                    "locator": row.locator,
                },
            )
        )
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def _ensure_collection(client: QdrantClient) -> None:
    if client.collection_exists(MEDIA_COLLECTION_NAME):
        return
    client.create_collection(
        collection_name=MEDIA_COLLECTION_NAME,
        vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
    )


def build_media_index(arguments: MediaIndexArguments) -> MediaIndexReport:
    source_sha256s, rows = asyncio.run(load_media_index_data())
    client = QdrantClient(url=arguments.qdrant_url)
    try:
        _ensure_collection(client)
        for source_sha256 in source_sha256s:
            client.delete(
                collection_name=MEDIA_COLLECTION_NAME,
                points_selector=FilterSelector(
                    filter=Filter(
                        must=[
                            FieldCondition(
                                key="source_sha256",
                                match=MatchValue(value=source_sha256),
                            )
                        ]
                    )
                ),
                wait=True,
            )
        if rows:
            model = TextEmbedding(model_name=EMBEDDING_MODEL_NAME)
            for batch in _point_batches(rows, model, arguments.batch_size):
                client.upsert(
                    collection_name=MEDIA_COLLECTION_NAME,
                    points=batch,
                    wait=True,
                )
        collection_count = client.count(
            collection_name=MEDIA_COLLECTION_NAME,
            exact=True,
        ).count
    finally:
        client.close()
    return MediaIndexReport(
        source_count=len(source_sha256s),
        indexed_points=len(rows),
        collection_count=collection_count,
    )


__all__ = ["MediaIndexArguments", "MediaIndexReport", "build_media_index"]
