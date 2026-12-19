"""DOCX 结构元素的确定性文本清洗。"""
from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.knowledge.ingestion.models import (
    ParsedSourceDocument,
    SourceBlock,
    SourceMediaReference,
    SourceParagraphBlock,
    SourceTableBlock,
)


NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
HORIZONTAL_WHITESPACE = re.compile(r"[^\S\n]+")
EXCESSIVE_LINE_BREAKS = re.compile(r"\n{3,}")


class CleanedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CleanedParagraphBlock(CleanedModel):
    kind: Literal["paragraph"] = "paragraph"
    element_index: int = Field(ge=0)
    paragraph_index: int = Field(ge=0)
    raw_text: str
    normalized_text: str
    style_name: str
    outline_level: int | None = Field(default=None, ge=1, le=9)
    heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    normalized_heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    is_navigation: bool
    media_references: tuple[SourceMediaReference, ...] = ()


class CleanedTableBlock(CleanedModel):
    kind: Literal["table"] = "table"
    element_index: int = Field(ge=0)
    table_index: int = Field(ge=0)
    raw_rows: tuple[tuple[str, ...], ...]
    normalized_rows: tuple[tuple[str, ...], ...]
    heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    normalized_heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    is_navigation: bool
    has_nested_tables: bool
    media_references: tuple[SourceMediaReference, ...] = ()

    @model_validator(mode="after")
    def validate_table_shape(self) -> Self:
        raw_shape = tuple(len(row) for row in self.raw_rows)
        normalized_shape = tuple(len(row) for row in self.normalized_rows)
        if raw_shape != normalized_shape:
            raise ValueError("清洗前后的表格形状必须一致")
        return self


CleanedBlock = Annotated[
    CleanedParagraphBlock | CleanedTableBlock,
    Field(discriminator="kind"),
]


class CleaningSummary(CleanedModel):
    source_block_count: int = Field(ge=0)
    retained_block_count: int = Field(ge=0)
    dropped_blank_paragraph_count: int = Field(ge=0)
    navigation_block_count: int = Field(ge=0)
    empty_table_count: int = Field(ge=0)
    raw_character_count: int = Field(ge=0)
    normalized_character_count: int = Field(ge=0)


class CleanedSourceDocument(CleanedModel):
    normalized_filename: NonBlankText
    normalized_source_sha256: Sha256
    section_count: int = Field(ge=1)
    blocks: tuple[CleanedBlock, ...]
    summary: CleaningSummary

    @model_validator(mode="after")
    def validate_summary(self) -> Self:
        if self.summary.retained_block_count != len(self.blocks):
            raise ValueError("保留块数量与清洗结果不一致")
        indexes = tuple(block.element_index for block in self.blocks)
        if indexes != tuple(sorted(set(indexes))):
            raise ValueError("清洗块 element_index 必须唯一且保持原文顺序")
        return self


def clean_source_document(document: ParsedSourceDocument) -> CleanedSourceDocument:
    blocks: list[CleanedBlock] = []
    dropped_blank_paragraph_count = 0
    empty_table_count = 0

    for block in document.blocks:
        cleaned_block = _clean_block(block)
        if cleaned_block is None:
            dropped_blank_paragraph_count += 1
            continue
        if isinstance(cleaned_block, CleanedTableBlock) and _table_is_empty(cleaned_block):
            empty_table_count += 1
        blocks.append(cleaned_block)

    cleaned_blocks = tuple(blocks)
    return CleanedSourceDocument(
        normalized_filename=document.normalized_filename,
        normalized_source_sha256=document.normalized_source_sha256,
        section_count=document.section_count,
        blocks=cleaned_blocks,
        summary=CleaningSummary(
            source_block_count=len(document.blocks),
            retained_block_count=len(cleaned_blocks),
            dropped_blank_paragraph_count=dropped_blank_paragraph_count,
            navigation_block_count=sum(block.is_navigation for block in cleaned_blocks),
            empty_table_count=empty_table_count,
            raw_character_count=sum(_raw_character_count(block) for block in cleaned_blocks),
            normalized_character_count=sum(
                _normalized_character_count(block) for block in cleaned_blocks
            ),
        ),
    )


def normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace("\u00a0", " ").replace("\u3000", " ")
    normalized = normalized.replace("\u200b", "").replace("\ufeff", "")
    normalized = CONTROL_CHARACTERS.sub("", normalized)
    normalized_lines = (
        HORIZONTAL_WHITESPACE.sub(" ", line).strip()
        for line in normalized.split("\n")
    )
    normalized = "\n".join(normalized_lines).strip()
    return EXCESSIVE_LINE_BREAKS.sub("\n\n", normalized)


def _clean_block(block: SourceBlock) -> CleanedBlock | None:
    normalized_heading_path = _normalize_heading_path(block.heading_path)
    if isinstance(block, SourceParagraphBlock):
        normalized_text = normalize_text(block.text)
        if not normalized_text and not block.media_references and block.outline_level is None:
            return None
        return CleanedParagraphBlock(
            element_index=block.element_index,
            paragraph_index=block.paragraph_index,
            raw_text=block.text,
            normalized_text=normalized_text,
            style_name=block.style_name,
            outline_level=block.outline_level,
            heading_path=block.heading_path,
            normalized_heading_path=normalized_heading_path,
            is_navigation=block.is_navigation,
            media_references=block.media_references,
        )

    return CleanedTableBlock(
        element_index=block.element_index,
        table_index=block.table_index,
        raw_rows=block.rows,
        normalized_rows=tuple(
            tuple(normalize_text(cell) for cell in row) for row in block.rows
        ),
        heading_path=block.heading_path,
        normalized_heading_path=normalized_heading_path,
        is_navigation=block.is_navigation,
        has_nested_tables=block.has_nested_tables,
        media_references=block.media_references,
    )


def _normalize_heading_path(heading_path: tuple[str, ...]) -> tuple[str, ...]:
    normalized = tuple(
        normalized_part
        for part in heading_path
        if (normalized_part := normalize_text(part))
    )
    if not normalized:
        raise ValueError("清洗后的标题路径不能为空")
    return normalized


def _table_is_empty(block: CleanedTableBlock) -> bool:
    return not block.media_references and not any(
        cell for row in block.normalized_rows for cell in row
    )


def _raw_character_count(block: CleanedBlock) -> int:
    if isinstance(block, CleanedParagraphBlock):
        return len(block.raw_text)
    return sum(len(cell) for row in block.raw_rows for cell in row)


def _normalized_character_count(block: CleanedBlock) -> int:
    if isinstance(block, CleanedParagraphBlock):
        return len(block.normalized_text)
    return sum(len(cell) for row in block.normalized_rows for cell in row)


__all__ = [
    "CleanedBlock",
    "CleanedParagraphBlock",
    "CleanedSourceDocument",
    "CleanedTableBlock",
    "CleaningSummary",
    "clean_source_document",
    "normalize_text",
]
