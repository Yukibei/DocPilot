"""知识媒体的中文上下文语义检索。"""
from __future__ import annotations

import asyncio
import os

from fastembed import TextEmbedding
from pydantic import BaseModel, ConfigDict, Field
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchAny
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.modules.knowledge.contracts import EMBEDDING_MODEL_NAME, MEDIA_COLLECTION_NAME


ORIGIN_QUERY = (
    "SELECT media_id, source_sha256, media_kind, content_type, object_key, "
    "section_path, locator, context_text, extracted_text, ocr_confidence "
    "FROM knowledge_media WHERE media_id = ANY(:media_ids)"
)


class MediaSearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question: str = Field(min_length=1)
    top_k: int = Field(default=8, ge=1, le=50)
    source_sha256s: tuple[str, ...] = ()
    media_kinds: tuple[str, ...] = ()


class MediaPayload(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    media_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_kind: str
    section_path: tuple[str, ...]
    locator: str


class MediaOrigin(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    media_id: str
    source_sha256: str
    media_kind: str
    content_type: str | None
    object_key: str | None
    section_path: tuple[str, ...]
    locator: str
    context_text: str
    extracted_text: str
    ocr_confidence: float | None


class MediaEvidence(MediaOrigin):
    score: float


class MediaSearcher:
    def __init__(self, qdrant_url: str, database_url: str | None = None) -> None:
        resolved_url = database_url or os.getenv("DATABASE_URL")
        if not resolved_url:
            raise ValueError("缺少 DATABASE_URL")
        self._model = TextEmbedding(model_name=EMBEDDING_MODEL_NAME)
        self._client = QdrantClient(url=qdrant_url, timeout=15, trust_env=False)
        self._engine = create_async_engine(resolved_url, pool_pre_ping=True)

    def _encode(self, question: str) -> list[float]:
        vector = next(self._model.embed([question]))
        return [float(value) for value in vector]

    @staticmethod
    def _filter(query: MediaSearchQuery) -> Filter | None:
        conditions: list[FieldCondition] = []
        if query.source_sha256s:
            conditions.append(
                FieldCondition(
                    key="source_sha256",
                    match=MatchAny(any=list(query.source_sha256s)),
                )
            )
        if query.media_kinds:
            conditions.append(
                FieldCondition(
                    key="media_kind",
                    match=MatchAny(any=list(query.media_kinds)),
                )
            )
        return Filter(must=conditions) if conditions else None

    async def _origins(self, media_ids: list[str]) -> dict[str, MediaOrigin]:
        async with self._engine.connect() as connection:
            result = await connection.execute(text(ORIGIN_QUERY), {"media_ids": media_ids})
            rows = tuple(MediaOrigin.model_validate(row._mapping) for row in result)
            return {row.media_id: row for row in rows}

    async def search(self, query: MediaSearchQuery) -> tuple[MediaEvidence, ...]:
        vector = await asyncio.to_thread(self._encode, query.question)
        response = await asyncio.to_thread(
            lambda: self._client.query_points(
                collection_name=MEDIA_COLLECTION_NAME,
                query=vector,
                limit=query.top_k,
                query_filter=self._filter(query),
                with_payload=True,
            )
        )
        scored = tuple(
            (MediaPayload.model_validate(point.payload or {}), float(point.score))
            for point in response.points
        )
        if not scored:
            return ()
        origins = await self._origins([payload.media_id for payload, _ in scored])
        return tuple(
            MediaEvidence(**origin.model_dump(), score=score)
            for payload, score in scored
            if (origin := origins.get(payload.media_id)) is not None
        )

    async def close(self) -> None:
        await self._engine.dispose()
        await asyncio.to_thread(self._client.close)


__all__ = ["MediaEvidence", "MediaSearchQuery", "MediaSearcher"]
