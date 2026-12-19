"""证据检索：Qdrant 负责语义召回，原文一律回 PostgreSQL 取。

Qdrant 的 payload 刻意不保存原文，避免向量库与事实源各存一份、日后出现不一致；
代价是每次检索多一次数据库往返，换来的是引用永远指向唯一事实源。
"""
from __future__ import annotations

import asyncio
import os

from fastembed import TextEmbedding
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from qdrant_client.models import FieldCondition, Filter, MatchAny
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.modules.knowledge.contracts import (
    COLLECTION_NAME,
    EMBEDDING_MODEL_NAME,
    Evidence,
    RetrievalQuery,
)


ORIGIN_QUERY = (
    "SELECT chunk_id, normalized_text FROM knowledge_chunks "
    "WHERE chunk_id = ANY(:chunk_ids)"
)


class EvidenceSearcher:
    """可复用的检索器：Embedding 模型加载耗时，必须跨查询复用。"""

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
    def _build_filter(query: RetrievalQuery) -> Filter | None:
        conditions: list[FieldCondition] = []
        if query.content_roles:
            conditions.append(
                FieldCondition(
                    key="content_role",
                    match=MatchAny(any=list(query.content_roles)),
                )
            )
        if query.reuse_policies:
            conditions.append(
                FieldCondition(
                    key="reuse_policy",
                    match=MatchAny(any=list(query.reuse_policies)),
                )
            )
        if query.source_sha256s:
            conditions.append(
                FieldCondition(
                    key="source_sha256",
                    match=MatchAny(any=list(query.source_sha256s)),
                )
            )
        return Filter(must=conditions) if conditions else None

    async def _load_origins(self, chunk_ids: list[str]) -> dict[str, str]:
        async with self._engine.connect() as connection:
            result = await connection.execute(
                text(ORIGIN_QUERY), {"chunk_ids": chunk_ids}
            )
            return {row.chunk_id: row.normalized_text for row in result}

    async def search(self, query: RetrievalQuery) -> tuple[Evidence, ...]:
        vector = await asyncio.to_thread(self._encode, query.question)
        response = None
        for attempt in range(2):
            try:
                response = await asyncio.to_thread(
                    lambda: self._client.query_points(
                        collection_name=COLLECTION_NAME,
                        query=vector,
                        limit=query.top_k,
                        query_filter=self._build_filter(query),
                        with_payload=True,
                    )
                )
                break
            except (ResponseHandlingException, UnexpectedResponse) as error:
                if attempt == 1:
                    raise RuntimeError("知识库检索服务暂时不可用，请稍后重试") from error
                await asyncio.sleep(0.4)
        if response is None:
            raise RuntimeError("知识库检索没有返回结果")
        points = [point for point in response.points if point.payload]
        if not points:
            return ()

        chunk_ids = [str(point.payload["chunk_id"]) for point in points]
        origins = await self._load_origins(chunk_ids)

        evidences: list[Evidence] = []
        for point in points:
            payload = point.payload or {}
            chunk_id = str(payload.get("chunk_id", ""))
            origin = origins.get(chunk_id)
            if not origin:
                # 向量库有而事实源没有，说明索引已过期，宁可少召回也不返回无法追溯的证据
                continue
            evidences.append(
                Evidence(
                    chunk_id=chunk_id,
                    source_sha256=str(payload.get("source_sha256") or ""),
                    score=float(point.score),
                    section_path=tuple(payload.get("section_path") or ("未知章节",)),
                    locator=str(payload.get("locator") or "未知定位"),
                    block_type=str(payload.get("block_type") or "paragraph"),
                    content_role=str(payload.get("content_role") or "method"),
                    reuse_policy=str(payload.get("reuse_policy") or "adaptable_method"),
                    requirement_kind=str(payload.get("requirement_kind") or "descriptive"),
                    normalized_text=origin,
                )
            )
        return tuple(evidences)

    async def aclose(self) -> None:
        self._client.close()
        await self._engine.dispose()
