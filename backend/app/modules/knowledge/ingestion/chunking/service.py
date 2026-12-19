"""清洗文档到切片快照的统一编排。"""
from __future__ import annotations

from app.modules.knowledge.ingestion.chunk_models import (
    ChunkCandidate,
    ChunkedSourceDocument,
    ChunkingSettings,
    ChunkingSummary,
    ParagraphChunkCandidate,
    TableChunkCandidate,
)
from app.modules.knowledge.ingestion.chunking.paragraphs import chunk_paragraph_group
from app.modules.knowledge.ingestion.chunking.tables import chunk_table_block
from app.modules.knowledge.ingestion.cleaner import (
    CleanedParagraphBlock,
    CleanedSourceDocument,
)


def chunk_cleaned_document(
    document: CleanedSourceDocument,
    settings: ChunkingSettings | None = None,
) -> ChunkedSourceDocument:
    active_settings = settings or ChunkingSettings()
    chunks: list[ChunkCandidate] = []
    paragraph_group: list[CleanedParagraphBlock] = []
    skipped_heading_count = 0
    skipped_media_only_count = 0
    empty_table_count = 0

    for block in document.blocks:
        if isinstance(block, CleanedParagraphBlock):
            if block.outline_level is not None:
                _flush_paragraph_group(
                    chunks,
                    paragraph_group,
                    document.normalized_source_sha256,
                    active_settings,
                )
                skipped_heading_count += 1
                continue
            if not block.normalized_text:
                _flush_paragraph_group(
                    chunks,
                    paragraph_group,
                    document.normalized_source_sha256,
                    active_settings,
                )
                skipped_media_only_count += 1
                continue
            if paragraph_group and not _same_context(paragraph_group[-1], block):
                _flush_paragraph_group(
                    chunks,
                    paragraph_group,
                    document.normalized_source_sha256,
                    active_settings,
                )
            paragraph_group.append(block)
            continue

        _flush_paragraph_group(
            chunks,
            paragraph_group,
            document.normalized_source_sha256,
            active_settings,
        )
        table_chunks = chunk_table_block(
            block,
            document.normalized_source_sha256,
            active_settings,
        )
        if not table_chunks:
            empty_table_count += 1
        chunks.extend(table_chunks)

    _flush_paragraph_group(
        chunks,
        paragraph_group,
        document.normalized_source_sha256,
        active_settings,
    )
    chunk_tuple = tuple(chunks)
    return ChunkedSourceDocument(
        normalized_filename=document.normalized_filename,
        normalized_source_sha256=document.normalized_source_sha256,
        settings=active_settings,
        chunks=chunk_tuple,
        summary=ChunkingSummary(
            input_cleaned_block_count=len(document.blocks),
            chunk_count=len(chunk_tuple),
            paragraph_chunk_count=sum(
                isinstance(chunk, ParagraphChunkCandidate) for chunk in chunk_tuple
            ),
            table_chunk_count=sum(
                isinstance(chunk, TableChunkCandidate) for chunk in chunk_tuple
            ),
            navigation_chunk_count=sum(chunk.is_navigation for chunk in chunk_tuple),
            skipped_heading_count=skipped_heading_count,
            skipped_media_only_count=skipped_media_only_count,
            empty_table_count=empty_table_count,
            oversized_chunk_count=sum(chunk.is_oversized for chunk in chunk_tuple),
        ),
    )


def _flush_paragraph_group(
    chunks: list[ChunkCandidate],
    paragraph_group: list[CleanedParagraphBlock],
    normalized_source_sha256: str,
    settings: ChunkingSettings,
) -> None:
    if not paragraph_group:
        return
    chunks.extend(
        chunk_paragraph_group(
            tuple(paragraph_group),
            normalized_source_sha256,
            settings,
        )
    )
    paragraph_group.clear()


def _same_context(
    left: CleanedParagraphBlock,
    right: CleanedParagraphBlock,
) -> bool:
    return (
        left.heading_path == right.heading_path
        and left.normalized_heading_path == right.normalized_heading_path
        and left.is_navigation is right.is_navigation
    )


__all__ = ["chunk_cleaned_document"]

