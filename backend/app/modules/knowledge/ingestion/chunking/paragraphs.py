"""同一章节内连续段落的确定性窗口切片。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.knowledge.ingestion.chunk_models import (
    ChunkingSettings,
    ParagraphChunkCandidate,
)
from app.modules.knowledge.ingestion.chunking.identity import (
    make_chunk_id,
    make_content_hash,
)
from app.modules.knowledge.ingestion.cleaner import (
    CleanedParagraphBlock,
    normalize_text,
)
from app.modules.knowledge.schemas import KnowledgeBlockType


SENTENCE_BOUNDARY = re.compile(r"(?<=[。！？；!?;])")


@dataclass(frozen=True, slots=True)
class _ParagraphPiece:
    raw_text: str
    normalized_text: str
    element_index: int
    paragraph_index: int
    heading_path: tuple[str, ...]
    normalized_heading_path: tuple[str, ...]
    is_navigation: bool


def chunk_paragraph_group(
    blocks: tuple[CleanedParagraphBlock, ...],
    normalized_source_sha256: str,
    settings: ChunkingSettings,
) -> tuple[ParagraphChunkCandidate, ...]:
    if not blocks:
        return ()
    _validate_group(blocks)
    pieces = tuple(
        piece
        for block in blocks
        for piece in _split_paragraph(block, settings.paragraph_max_characters)
    )
    return _build_windows(pieces, normalized_source_sha256, settings)


def _validate_group(blocks: tuple[CleanedParagraphBlock, ...]) -> None:
    first = blocks[0]
    for block in blocks:
        if block.outline_level is not None:
            raise ValueError("标题段落不能进入正文切片窗口")
        if not block.normalized_text:
            raise ValueError("空段落或纯媒体段落不能进入正文窗口")
        if (
            block.heading_path != first.heading_path
            or block.normalized_heading_path != first.normalized_heading_path
            or block.is_navigation is not first.is_navigation
        ):
            raise ValueError("正文切片窗口不能跨标题路径或导航边界")


def _split_paragraph(
    block: CleanedParagraphBlock,
    max_characters: int,
) -> tuple[_ParagraphPiece, ...]:
    return tuple(
        _ParagraphPiece(
            raw_text=raw_segment,
            normalized_text=normalize_text(raw_segment),
            element_index=block.element_index,
            paragraph_index=block.paragraph_index,
            heading_path=block.heading_path,
            normalized_heading_path=block.normalized_heading_path,
            is_navigation=block.is_navigation,
        )
        for raw_segment in _split_raw_text(block.raw_text, max_characters)
    )


def _split_raw_text(raw_text: str, max_characters: int) -> tuple[str, ...]:
    if len(normalize_text(raw_text)) <= max_characters:
        return (raw_text,)

    fragments: list[str] = []
    for sentence in SENTENCE_BOUNDARY.split(raw_text):
        if not normalize_text(sentence):
            continue
        fragments.extend(
            sentence[offset : offset + max_characters]
            for offset in range(0, len(sentence), max_characters)
        )

    segments: list[str] = []
    current = ""
    for fragment in fragments:
        candidate = current + fragment
        if current and len(normalize_text(candidate)) > max_characters:
            segments.append(current)
            current = fragment
        else:
            current = candidate
    if current:
        segments.append(current)
    return tuple(segments)


def _build_windows(
    pieces: tuple[_ParagraphPiece, ...],
    source_hash: str,
    settings: ChunkingSettings,
) -> tuple[ParagraphChunkCandidate, ...]:
    chunks: list[ParagraphChunkCandidate] = []
    start = 0
    while start < len(pieces):
        end = _window_end(pieces, start, settings)
        chunks.append(_make_candidate(pieces[start:end], source_hash))
        if end >= len(pieces):
            break
        start = _next_window_start(
            pieces,
            start,
            end,
            settings.paragraph_overlap_characters,
        )
    return tuple(chunks)


def _window_end(
    pieces: tuple[_ParagraphPiece, ...],
    start: int,
    settings: ChunkingSettings,
) -> int:
    end = start
    character_count = 0
    while end < len(pieces):
        separator_length = 0
        if end > start and pieces[end - 1].paragraph_index != pieces[end].paragraph_index:
            separator_length = 1
        proposed_count = character_count + separator_length + len(
            pieces[end].normalized_text
        )
        if end > start and proposed_count > settings.paragraph_max_characters:
            break
        character_count = proposed_count
        end += 1
        if character_count >= settings.paragraph_target_characters:
            break
    return end


def _next_window_start(
    pieces: tuple[_ParagraphPiece, ...],
    current_start: int,
    current_end: int,
    overlap_characters: int,
) -> int:
    next_start = current_end
    overlap_length = 0
    for index in range(current_end - 1, current_start, -1):
        piece_length = len(pieces[index].normalized_text)
        if overlap_length + piece_length > overlap_characters:
            break
        overlap_length += piece_length
        next_start = index
    return next_start


def _make_candidate(
    pieces: tuple[_ParagraphPiece, ...],
    source_hash: str,
) -> ParagraphChunkCandidate:
    raw_text, normalized_text = _join_pieces(pieces)
    content_hash = make_content_hash(normalized_text)
    block_type = (
        KnowledgeBlockType.NAVIGATION
        if pieces[0].is_navigation
        else KnowledgeBlockType.PARAGRAPH
    )
    location = (
        f"paragraph:{pieces[0].paragraph_index}:{pieces[-1].paragraph_index}:"
        f"{pieces[0].element_index}:{pieces[-1].element_index}"
    )
    return ParagraphChunkCandidate(
        chunk_id=make_chunk_id(source_hash, block_type, location, content_hash),
        normalized_source_sha256=source_hash,
        block_type=block_type,
        heading_path=pieces[0].heading_path,
        normalized_heading_path=pieces[0].normalized_heading_path,
        element_start_index=pieces[0].element_index,
        element_end_index=pieces[-1].element_index,
        paragraph_start=pieces[0].paragraph_index,
        paragraph_end=pieces[-1].paragraph_index,
        raw_text=raw_text,
        normalized_text=normalized_text,
        content_hash=content_hash,
        is_navigation=pieces[0].is_navigation,
        is_oversized=False,
    )


def _join_pieces(pieces: tuple[_ParagraphPiece, ...]) -> tuple[str, str]:
    raw_parts = [pieces[0].raw_text]
    normalized_parts = [pieces[0].normalized_text]
    for previous, current in zip(pieces[:-1], pieces[1:], strict=True):
        separator = "" if previous.paragraph_index == current.paragraph_index else "\n"
        raw_parts.extend((separator, current.raw_text))
        normalized_parts.extend((separator, current.normalized_text))
    return "".join(raw_parts), "".join(normalized_parts)


__all__ = ["chunk_paragraph_group"]
