"""DOCX 结构读取阶段的强类型结果。"""
from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class SourceMediaKind(StrEnum):
    IMAGE = "image"
    EMBEDDED_OBJECT = "embedded_object"
    CHART = "chart"
    EXTERNAL_MEDIA = "external_media"


class SourceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceMediaReference(SourceModel):
    relationship_id: NonBlankText
    relationship_type: NonBlankText
    target_name: NonBlankText
    content_type: str | None = None
    media_kind: SourceMediaKind
    needs_ocr: bool
    needs_visual_parse: bool


class SourceParagraphBlock(SourceModel):
    kind: Literal["paragraph"] = "paragraph"
    element_index: int = Field(ge=0)
    paragraph_index: int = Field(ge=0)
    text: str
    style_name: str
    outline_level: int | None = Field(default=None, ge=1, le=9)
    heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    is_navigation: bool
    media_references: tuple[SourceMediaReference, ...] = ()


class SourceTableBlock(SourceModel):
    kind: Literal["table"] = "table"
    element_index: int = Field(ge=0)
    table_index: int = Field(ge=0)
    rows: tuple[tuple[str, ...], ...]
    heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    is_navigation: bool
    has_nested_tables: bool
    media_references: tuple[SourceMediaReference, ...] = ()


SourceBlock = Annotated[
    SourceParagraphBlock | SourceTableBlock,
    Field(discriminator="kind"),
]


class ParsedSourceDocument(SourceModel):
    schema_version: Literal["1.0"] = "1.0"
    normalized_filename: NonBlankText
    normalized_source_sha256: Sha256
    body_element_count: int = Field(ge=0)
    paragraph_count: int = Field(ge=0)
    table_count: int = Field(ge=0)
    media_reference_count: int = Field(ge=0)
    section_count: int = Field(ge=1)
    blocks: tuple[SourceBlock, ...]

    @model_validator(mode="after")
    def validate_counts_and_indexes(self) -> Self:
        expected_element_indexes = tuple(range(len(self.blocks)))
        actual_element_indexes = tuple(block.element_index for block in self.blocks)
        if actual_element_indexes != expected_element_indexes:
            raise ValueError("element_index 必须从 0 开始按正文顺序连续递增")

        paragraphs = tuple(
            block for block in self.blocks if isinstance(block, SourceParagraphBlock)
        )
        tables = tuple(
            block for block in self.blocks if isinstance(block, SourceTableBlock)
        )
        if self.body_element_count != len(self.blocks):
            raise ValueError("body_element_count 与正文元素数量不一致")
        if self.paragraph_count != len(paragraphs):
            raise ValueError("paragraph_count 与段落数量不一致")
        if self.table_count != len(tables):
            raise ValueError("table_count 与表格数量不一致")

        paragraph_indexes = tuple(block.paragraph_index for block in paragraphs)
        if paragraph_indexes != tuple(range(len(paragraphs))):
            raise ValueError("paragraph_index 必须从 0 开始连续递增")
        table_indexes = tuple(block.table_index for block in tables)
        if table_indexes != tuple(range(len(tables))):
            raise ValueError("table_index 必须从 0 开始连续递增")

        media_count = sum(len(block.media_references) for block in self.blocks)
        if self.media_reference_count != media_count:
            raise ValueError("media_reference_count 与媒体引用数量不一致")
        return self


__all__ = [
    "ParsedSourceDocument",
    "SourceBlock",
    "SourceMediaKind",
    "SourceMediaReference",
    "SourceParagraphBlock",
    "SourceTableBlock",
]
