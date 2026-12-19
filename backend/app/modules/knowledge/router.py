"""知识库检索 API。

检索器持有 Embedding 模型，首次加载需数秒，因此按进程复用单例；
初始化放进线程并加锁，避免并发首次请求时重复加载模型。
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.modules.knowledge.contracts import QDRANT_URL, Evidence, RetrievalQuery
from app.modules.knowledge.cad.assets.router import router as cad_assets_router
from app.modules.knowledge.generation.api import router as generation_router
from app.modules.knowledge.intake.api import router as intake_router
from app.modules.knowledge.intake.tender_api import router as tender_intake_router
from app.modules.knowledge.methodology import router as methodology_router
from app.modules.knowledge.media.router import router as media_router
from app.modules.knowledge.retrieval.searcher import EvidenceSearcher


router = APIRouter(prefix="/knowledge", tags=["knowledge"])

STATS_QUERY = (
    "SELECT s.source_filename, s.chunk_count, "
    "COUNT(c.chunk_id) FILTER (WHERE c.is_navigation = false) AS indexed_count "
    "FROM knowledge_sources s LEFT JOIN knowledge_chunks c ON c.source_id = s.id "
    "WHERE s.status = 'ready' "
    "GROUP BY s.id, s.source_filename, s.chunk_count "
    "ORDER BY s.created_at DESC LIMIT 1"
)
SOURCE_STATS_QUERY = (
    "SELECT s.source_filename, s.chunk_count, "
    "COUNT(c.chunk_id) FILTER (WHERE c.is_navigation = false) AS indexed_count "
    "FROM knowledge_sources s LEFT JOIN knowledge_chunks c ON c.source_id = s.id "
    "WHERE s.status = 'ready' AND s.source_sha256 = :source_sha256 "
    "GROUP BY s.id, s.source_filename, s.chunk_count"
)
SECTIONS_QUERY = (
    "SELECT section_path, COUNT(*) AS chunk_count "
    "FROM knowledge_chunks WHERE is_navigation = false "
    "GROUP BY section_path ORDER BY MIN(element_start_index)"
)
SOURCE_SECTIONS_QUERY = (
    "SELECT c.section_path, COUNT(*) AS chunk_count "
    "FROM knowledge_chunks c JOIN knowledge_sources s ON s.id = c.source_id "
    "WHERE c.is_navigation = false AND s.status = 'ready' AND s.source_sha256 = :source_sha256 "
    "GROUP BY c.section_path ORDER BY MIN(c.element_start_index)"
)
CHUNK_QUERY = (
    "SELECT chunk_id, section_path, locator, content_role, reuse_policy, "
    "requirement_kind, normalized_text, raw_text "
    "FROM knowledge_chunks WHERE chunk_id = :chunk_id"
)
SECTION_CHUNKS_QUERY = (
    "SELECT chunk_id, section_path, locator, content_role, reuse_policy, "
    "requirement_kind, normalized_text "
    "FROM knowledge_chunks "
    "WHERE is_navigation = false AND section_path = string_to_array(:section_path, ' > ') "
    "ORDER BY element_start_index LIMIT :limit"
)
SOURCE_SECTION_CHUNKS_QUERY = (
    "SELECT c.chunk_id, c.section_path, c.locator, c.content_role, c.reuse_policy, "
    "c.requirement_kind, c.normalized_text "
    "FROM knowledge_chunks c JOIN knowledge_sources s ON s.id = c.source_id "
    "WHERE c.is_navigation = false AND s.source_sha256 = :source_sha256 "
    "AND c.section_path = string_to_array(:section_path, ' > ') "
    "ORDER BY c.element_start_index LIMIT :limit"
)
TAGS_QUERY = (
    "SELECT reuse_policy, content_role, requirement_kind, COUNT(*) AS chunk_count "
    "FROM knowledge_chunks WHERE is_navigation = false "
    "GROUP BY reuse_policy, content_role, requirement_kind "
    "ORDER BY chunk_count DESC"
)
SOURCE_TAGS_QUERY = (
    "SELECT c.reuse_policy, c.content_role, c.requirement_kind, COUNT(*) AS chunk_count "
    "FROM knowledge_chunks c JOIN knowledge_sources s ON s.id = c.source_id "
    "WHERE c.is_navigation = false AND s.status = 'ready' AND s.source_sha256 = :source_sha256 "
    "GROUP BY c.reuse_policy, c.content_role, c.requirement_kind "
    "ORDER BY chunk_count DESC"
)
SOURCES_QUERY = (
    "SELECT s.source_sha256, s.source_filename, "
    "COUNT(c.chunk_id) FILTER (WHERE c.is_navigation = false) AS indexed_count "
    "FROM knowledge_sources s LEFT JOIN knowledge_chunks c ON c.source_id = s.id "
    "WHERE s.status = 'ready' "
    "GROUP BY s.id, s.source_sha256, s.source_filename ORDER BY s.created_at"
)

_searcher: EvidenceSearcher | None = None
_searcher_lock = asyncio.Lock()


async def _get_searcher() -> EvidenceSearcher:
    global _searcher
    if _searcher is None:
        async with _searcher_lock:
            if _searcher is None:
                _searcher = await asyncio.to_thread(
                    EvidenceSearcher, QDRANT_URL, settings.database_url
                )
    return _searcher


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=8, ge=1, le=30)
    content_roles: tuple[str, ...] = Field(default=())
    reuse_policies: tuple[str, ...] = Field(default=())
    source_sha256s: tuple[str, ...] = Field(default=())


class KnowledgeSourceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_sha256: str
    source_filename: str
    indexed_count: int


class EvidenceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str
    score: float
    section_path: tuple[str, ...]
    locator: str
    content_role: str
    reuse_policy: str
    requirement_kind: str
    text: str
    reusable: bool
    needs_manual_review: bool

    @classmethod
    def of(cls, evidence: Evidence) -> "EvidenceView":
        return cls(
            chunk_id=evidence.chunk_id,
            score=evidence.score,
            section_path=evidence.section_path,
            locator=evidence.locator,
            content_role=evidence.content_role,
            reuse_policy=evidence.reuse_policy,
            requirement_kind=evidence.requirement_kind,
            text=evidence.normalized_text,
            reusable=evidence.reusable_for_new_project,
            needs_manual_review=evidence.needs_manual_review,
        )


class SearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question: str
    evidences: tuple[EvidenceView, ...]


class SectionNode(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    section_path: tuple[str, ...]
    chunk_count: int


class KnowledgeStats(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_filename: str
    chunk_count: int
    indexed_count: int


class TagBucket(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reuse_policy: str
    content_role: str
    requirement_kind: str
    chunk_count: int


class ChunkDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str
    section_path: tuple[str, ...]
    locator: str
    content_role: str
    reuse_policy: str
    requirement_kind: str
    normalized_text: str
    raw_text: str


async def _fetch_one(query: str, params: dict[str, object] | None = None):
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text(query), params or {})
            return result.one_or_none()
    finally:
        await engine.dispose()


async def _fetch_all(query: str, params: dict[str, object] | None = None):
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text(query), params or {})
            return result.all()
    finally:
        await engine.dispose()


@router.get("/stats", response_model=KnowledgeStats)
async def read_stats(source_sha256: str | None = None) -> KnowledgeStats:
    row = await _fetch_one(
        SOURCE_STATS_QUERY if source_sha256 else STATS_QUERY,
        {"source_sha256": source_sha256} if source_sha256 else None,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="知识库尚未导入任何知识源"
        )
    return KnowledgeStats(
        source_filename=row.source_filename,
        chunk_count=row.chunk_count,
        indexed_count=row.indexed_count,
    )


@router.get("/sections", response_model=tuple[SectionNode, ...])
async def read_sections(source_sha256: str | None = None) -> tuple[SectionNode, ...]:
    rows = await _fetch_all(
        SOURCE_SECTIONS_QUERY if source_sha256 else SECTIONS_QUERY,
        {"source_sha256": source_sha256} if source_sha256 else None,
    )
    return tuple(
        SectionNode(section_path=tuple(row.section_path), chunk_count=row.chunk_count)
        for row in rows
    )


@router.get("/tags", response_model=tuple[TagBucket, ...])
async def read_tags(source_sha256: str | None = None) -> tuple[TagBucket, ...]:
    rows = await _fetch_all(
        SOURCE_TAGS_QUERY if source_sha256 else TAGS_QUERY,
        {"source_sha256": source_sha256} if source_sha256 else None,
    )
    return tuple(
        TagBucket(
            reuse_policy=row.reuse_policy,
            content_role=row.content_role,
            requirement_kind=row.requirement_kind,
            chunk_count=row.chunk_count,
        )
        for row in rows
    )


@router.get("/chunks/{chunk_id}", response_model=ChunkDetail)
async def read_chunk(chunk_id: str) -> ChunkDetail:
    row = await _fetch_one(CHUNK_QUERY, {"chunk_id": chunk_id})
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="知识切片不存在"
        )
    return ChunkDetail(
        chunk_id=row.chunk_id,
        section_path=tuple(row.section_path),
        locator=row.locator,
        content_role=row.content_role,
        reuse_policy=row.reuse_policy,
        requirement_kind=row.requirement_kind,
        normalized_text=row.normalized_text,
        raw_text=row.raw_text,
    )


@router.get("/chunks", response_model=tuple[EvidenceView, ...])
async def read_section_chunks(
    section_path: str,
    limit: int = 80,
    source_sha256: str | None = None,
) -> tuple[EvidenceView, ...]:
    if not section_path.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="章节路径不能为空")
    bounded_limit = min(max(limit, 1), 200)
    rows = await _fetch_all(
        SOURCE_SECTION_CHUNKS_QUERY if source_sha256 else SECTION_CHUNKS_QUERY,
        {
            "section_path": section_path,
            "limit": bounded_limit,
            **({"source_sha256": source_sha256} if source_sha256 else {}),
        },
    )
    return tuple(
        EvidenceView(
            chunk_id=row.chunk_id,
            score=1.0,
            section_path=tuple(row.section_path),
            locator=row.locator,
            content_role=row.content_role,
            reuse_policy=row.reuse_policy,
            requirement_kind=row.requirement_kind,
            text=row.normalized_text,
            reusable=row.reuse_policy in {"adaptable_method", "quote_required"},
            needs_manual_review=row.reuse_policy in {
                "same_project_only", "resource_commitment", "credential_evidence"
            },
        )
        for row in rows
    )


@router.get("/sources", response_model=tuple[KnowledgeSourceView, ...])
async def read_sources() -> tuple[KnowledgeSourceView, ...]:
    rows = await _fetch_all(SOURCES_QUERY)
    return tuple(
        KnowledgeSourceView(
            source_sha256=row.source_sha256,
            source_filename=row.source_filename,
            indexed_count=row.indexed_count,
        )
        for row in rows
    )


@router.post("/search", response_model=SearchResponse)
async def search_evidence(payload: SearchRequest) -> SearchResponse:
    searcher = await _get_searcher()
    evidences = await searcher.search(
        RetrievalQuery(
            question=payload.question,
            top_k=payload.top_k,
            content_roles=payload.content_roles,
            reuse_policies=payload.reuse_policies,
            source_sha256s=payload.source_sha256s,
        )
    )
    return SearchResponse(
        question=payload.question,
        evidences=tuple(EvidenceView.of(evidence) for evidence in evidences),
    )


router.include_router(generation_router)
router.include_router(cad_assets_router)
router.include_router(intake_router)
router.include_router(tender_intake_router)
router.include_router(methodology_router)
router.include_router(media_router)
