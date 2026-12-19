"""知识媒体查询、语义检索与原件读取接口。"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.responses import StreamingResponse

from app.config import settings
from app.infrastructure.storage.port import ObjectStorage
from app.modules.knowledge.contracts import QDRANT_URL
from app.modules.knowledge.media.searcher import (
    MediaEvidence,
    MediaSearchQuery,
    MediaSearcher,
)


router = APIRouter(prefix="/media", tags=["knowledge-media"])
MEDIA_QUERY = (
    "SELECT media_id, source_sha256, media_kind, content_type, object_key, "
    "section_path, locator, context_text, extracted_text, ocr_confidence "
    "FROM knowledge_media ORDER BY created_at, element_index"
)
SOURCE_MEDIA_QUERY = (
    "SELECT media_id, source_sha256, media_kind, content_type, object_key, "
    "section_path, locator, context_text, extracted_text, ocr_confidence "
    "FROM knowledge_media WHERE source_sha256 = :source_sha256 "
    "ORDER BY created_at, element_index"
)
MEDIA_DETAIL_QUERY = (
    "SELECT media_id, source_sha256, media_kind, content_type, object_key, "
    "section_path, locator, context_text, extracted_text, ocr_confidence "
    "FROM knowledge_media WHERE media_id = :media_id"
)


class MediaView(BaseModel):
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
    score: float | None = None

    @classmethod
    def from_evidence(cls, evidence: MediaEvidence) -> "MediaView":
        return cls(**evidence.model_dump())


class MediaSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=8, ge=1, le=30)
    source_sha256s: tuple[str, ...] = ()
    media_kinds: tuple[str, ...] = ()


_searcher: MediaSearcher | None = None
_searcher_lock = asyncio.Lock()


async def _get_searcher() -> MediaSearcher:
    global _searcher
    if _searcher is None:
        async with _searcher_lock:
            if _searcher is None:
                _searcher = await asyncio.to_thread(
                    MediaSearcher,
                    QDRANT_URL,
                    settings.database_url,
                )
    return _searcher


async def _rows(
    query: str,
    parameters: Mapping[str, object],
) -> tuple[MediaView, ...]:
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text(query), parameters)
            return tuple(MediaView.model_validate(row._mapping) for row in result)
    finally:
        await engine.dispose()


@router.get("", response_model=tuple[MediaView, ...])
async def list_media(source_sha256: str | None = None) -> tuple[MediaView, ...]:
    if source_sha256 is None:
        return await _rows(MEDIA_QUERY, {})
    return await _rows(SOURCE_MEDIA_QUERY, {"source_sha256": source_sha256})


@router.post("/search", response_model=tuple[MediaView, ...])
async def search_media(payload: MediaSearchRequest) -> tuple[MediaView, ...]:
    searcher = await _get_searcher()
    evidences = await searcher.search(
        MediaSearchQuery(
            question=payload.question,
            top_k=payload.top_k,
            source_sha256s=payload.source_sha256s,
            media_kinds=payload.media_kinds,
        )
    )
    return tuple(MediaView.from_evidence(evidence) for evidence in evidences)


@router.get("/{media_id}", response_model=MediaView)
async def read_media(media_id: str) -> MediaView:
    rows = await _rows(MEDIA_DETAIL_QUERY, {"media_id": media_id})
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "知识媒体不存在")
    return rows[0]


@router.get("/{media_id}/content")
async def read_media_content(media_id: str, request: Request) -> StreamingResponse:
    media = await read_media(media_id)
    if media.object_key is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "该媒体没有可读取的内嵌原件")
    storage: ObjectStorage = request.app.state.object_storage
    if not await storage.object_exists(media.object_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "媒体原件不存在")
    return StreamingResponse(
        storage.iter_object(media.object_key),
        media_type=media.content_type or "application/octet-stream",
    )


__all__ = ["router"]
