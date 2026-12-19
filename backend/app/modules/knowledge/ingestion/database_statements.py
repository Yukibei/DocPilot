"""知识切片导入使用的 PostgreSQL 语句和强类型参数。"""
from __future__ import annotations

from typing import TypedDict
from uuid import UUID

from sqlalchemy import text


class SourceUpsertParameters(TypedDict):
    source_filename: str
    source_sha256: str
    chunk_snapshot_sha256: str
    tagged_snapshot_sha256: str
    chunk_count: int


class SourceIdParameters(TypedDict):
    source_id: UUID


class ChunkInsertParameters(TypedDict):
    chunk_id: str
    source_id: UUID
    source_sha256: str
    block_type: str
    content_role: str
    reuse_policy: str
    requirement_kind: str
    section_path: list[str]
    locator: str
    element_start_index: int
    element_end_index: int
    paragraph_start: int | None
    paragraph_end: int | None
    table_index: int | None
    header_row_index: int | None
    row_start: int | None
    row_end: int | None
    raw_text: str
    normalized_text: str
    content_hash: str
    is_navigation: bool
    is_oversized: bool


class MediaInsertParameters(TypedDict):
    media_id: str
    source_id: UUID
    source_sha256: str
    element_index: int
    section_path: list[str]
    locator: str
    relationship_id: str
    relationship_type: str
    target_name: str
    media_kind: str
    content_type: str | None
    object_key: str | None
    content_sha256: str | None
    byte_size: int | None
    context_text: str
    extracted_text: str
    index_text: str
    ocr_confidence: float | None
    status: str


UPSERT_SOURCE_SQL = text(
    """
    INSERT INTO knowledge_sources (
        source_filename, source_sha256, chunk_snapshot_sha256,
        tagged_snapshot_sha256, chunk_count, status
    ) VALUES (
        :source_filename, :source_sha256, :chunk_snapshot_sha256,
        :tagged_snapshot_sha256, :chunk_count, 'building'
    )
    ON CONFLICT (source_sha256) DO UPDATE SET
        source_filename = EXCLUDED.source_filename,
        chunk_snapshot_sha256 = EXCLUDED.chunk_snapshot_sha256,
        tagged_snapshot_sha256 = EXCLUDED.tagged_snapshot_sha256,
        chunk_count = EXCLUDED.chunk_count,
        status = 'building'
    RETURNING id
    """
)
DELETE_CHUNKS_SQL = text(
    "DELETE FROM knowledge_chunks WHERE source_id = :source_id"
)
DELETE_MEDIA_SQL = text(
    "DELETE FROM knowledge_media WHERE source_id = :source_id"
)
INSERT_CHUNK_SQL = text(
    """
    INSERT INTO knowledge_chunks (
        chunk_id, source_id, source_sha256, block_type, content_role,
        reuse_policy, requirement_kind, section_path, locator,
        element_start_index, element_end_index, paragraph_start,
        paragraph_end, table_index, header_row_index, row_start, row_end,
        raw_text, normalized_text, content_hash, is_navigation, is_oversized
    ) VALUES (
        :chunk_id, :source_id, :source_sha256, :block_type, :content_role,
        :reuse_policy, :requirement_kind, :section_path, :locator,
        :element_start_index, :element_end_index, :paragraph_start,
        :paragraph_end, :table_index, :header_row_index, :row_start, :row_end,
        :raw_text, :normalized_text, :content_hash, :is_navigation, :is_oversized
    )
    """
)
INSERT_MEDIA_SQL = text(
    """
    INSERT INTO knowledge_media (
        media_id, source_id, source_sha256, element_index, section_path,
        locator, relationship_id, relationship_type, target_name, media_kind,
        content_type, object_key, content_sha256, byte_size, context_text,
        extracted_text, index_text, ocr_confidence, status
    ) VALUES (
        :media_id, :source_id, :source_sha256, :element_index, :section_path,
        :locator, :relationship_id, :relationship_type, :target_name, :media_kind,
        :content_type, :object_key, :content_sha256, :byte_size, :context_text,
        :extracted_text, :index_text, :ocr_confidence, :status
    )
    """
)
COUNT_CHUNKS_SQL = text(
    "SELECT count(*) FROM knowledge_chunks WHERE source_id = :source_id"
)
COUNT_MEDIA_SQL = text(
    "SELECT count(*) FROM knowledge_media WHERE source_id = :source_id"
)
MARK_READY_SQL = text(
    "UPDATE knowledge_sources SET status = 'ready' WHERE id = :source_id"
)


__all__ = [
    "ChunkInsertParameters",
    "COUNT_CHUNKS_SQL",
    "COUNT_MEDIA_SQL",
    "DELETE_CHUNKS_SQL",
    "DELETE_MEDIA_SQL",
    "INSERT_CHUNK_SQL",
    "INSERT_MEDIA_SQL",
    "MARK_READY_SQL",
    "MediaInsertParameters",
    "SourceIdParameters",
    "SourceUpsertParameters",
    "UPSERT_SOURCE_SQL",
]
