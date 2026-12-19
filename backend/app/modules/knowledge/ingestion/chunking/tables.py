"""表格行分组和表头重复。"""
from __future__ import annotations

from app.modules.knowledge.ingestion.chunk_models import (
    ChunkingSettings,
    TableChunkCandidate,
)
from app.modules.knowledge.ingestion.chunking.identity import (
    make_chunk_id,
    make_content_hash,
)
from app.modules.knowledge.ingestion.cleaner import CleanedTableBlock
from app.modules.knowledge.schemas import KnowledgeBlockType


def chunk_table_block(
    block: CleanedTableBlock,
    normalized_source_sha256: str,
    settings: ChunkingSettings,
) -> tuple[TableChunkCandidate, ...]:
    if not any(cell for row in block.normalized_rows for cell in row):
        return ()

    header_row_index = 0 if len(block.normalized_rows) > 1 else None
    first_data_row = 1 if header_row_index is not None else 0
    groups: list[tuple[int, ...]] = []
    current: list[int] = []

    for row_index in range(first_data_row, len(block.normalized_rows)):
        proposed = (*current, row_index)
        proposed_text = _serialize_rows(
            block.normalized_rows,
            header_row_index,
            proposed,
        )
        if current and (
            len(current) >= settings.table_max_data_rows
            or len(proposed_text) > settings.table_warning_characters
        ):
            groups.append(tuple(current))
            current = [row_index]
        else:
            current.append(row_index)
        if len(current) == settings.table_max_data_rows:
            groups.append(tuple(current))
            current = []
    if current:
        groups.append(tuple(current))

    return tuple(
        _make_candidate(
            block,
            row_indexes,
            header_row_index,
            normalized_source_sha256,
            settings,
        )
        for row_indexes in groups
    )


def _make_candidate(
    block: CleanedTableBlock,
    row_indexes: tuple[int, ...],
    header_row_index: int | None,
    normalized_source_sha256: str,
    settings: ChunkingSettings,
) -> TableChunkCandidate:
    raw_text = _serialize_rows(block.raw_rows, header_row_index, row_indexes)
    normalized_text = _serialize_rows(
        block.normalized_rows,
        header_row_index,
        row_indexes,
    )
    content_hash = make_content_hash(normalized_text)
    location = f"table:{block.table_index}:{row_indexes[0]}:{row_indexes[-1]}"
    return TableChunkCandidate(
        chunk_id=make_chunk_id(
            normalized_source_sha256,
            KnowledgeBlockType.TABLE_ROWS,
            location,
            content_hash,
        ),
        normalized_source_sha256=normalized_source_sha256,
        heading_path=block.heading_path,
        normalized_heading_path=block.normalized_heading_path,
        element_start_index=block.element_index,
        element_end_index=block.element_index,
        table_index=block.table_index,
        header_row_index=header_row_index,
        row_start=row_indexes[0],
        row_end=row_indexes[-1],
        raw_text=raw_text,
        normalized_text=normalized_text,
        content_hash=content_hash,
        is_navigation=block.is_navigation,
        is_oversized=len(normalized_text) > settings.table_warning_characters,
    )


def _serialize_rows(
    rows: tuple[tuple[str, ...], ...],
    header_row_index: int | None,
    data_row_indexes: tuple[int, ...],
) -> str:
    selected_rows: list[tuple[str, ...]] = []
    if header_row_index is not None:
        selected_rows.append(rows[header_row_index])
    selected_rows.extend(rows[index] for index in data_row_indexes)
    return "\n".join("\t".join(row) for row in selected_rows)


__all__ = ["chunk_table_block"]
