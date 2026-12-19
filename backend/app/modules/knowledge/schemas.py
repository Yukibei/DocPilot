"""知识库解析、检索和引用共用的强类型契约。"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonEmptyText = Annotated[str, StringConstraints(min_length=1)]


class KnowledgeBlockType(StrEnum):
    PARAGRAPH = "paragraph"
    TABLE_ROWS = "table_rows"
    IMAGE_REF = "image_ref"
    HEADING = "heading"
    NAVIGATION = "navigation"


class KnowledgeContentRole(StrEnum):
    PROJECT_FACT = "project_fact"
    STANDARD_BASIS = "standard_basis"
    TECHNICAL_PARAMETER = "technical_parameter"
    CONSTRUCTION_METHOD = "construction_method"
    PROCESS_STEP = "process_step"
    RESOURCE = "resource"
    QUALIFICATION = "qualification"
    PERFORMANCE = "performance"
    COMMITMENT = "commitment"
    GENERAL_REFERENCE = "general_reference"
    NAVIGATION = "navigation"


class KnowledgeReusePolicy(StrEnum):
    REUSABLE = "reusable"
    SAME_PROJECT_ONLY = "same_project_only"
    REFERENCE_ONLY = "reference_only"
    HUMAN_CONFIRMATION = "human_confirmation"


class KnowledgeSourceQuality(StrEnum):
    NATIVE_TEXT = "native_text"
    LEGACY_CONVERTED_TEXT = "legacy_converted_text"
    TABLE = "table"
    OCR = "ocr"
    VISUAL_PARSE = "visual_parse"


class KnowledgeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class KnowledgeSource(KnowledgeModel):
    source_id: UUID
    original_filename: NonEmptyText
    normalized_filename: NonEmptyText
    source_sha256: Sha256
    normalized_source_sha256: Sha256
    document_version: int = Field(ge=1)
    original_size_bytes: int = Field(gt=0)
    normalized_size_bytes: int = Field(gt=0)


class KnowledgeLocation(KnowledgeModel):
    heading_path: tuple[NonEmptyText, ...] = Field(min_length=1)
    element_index: int = Field(ge=0)
    paragraph_start: int | None = Field(default=None, ge=0)
    paragraph_end: int | None = Field(default=None, ge=0)
    table_index: int | None = Field(default=None, ge=0)
    row_start: int | None = Field(default=None, ge=0)
    row_end: int | None = Field(default=None, ge=0)

    @field_validator("heading_path")
    @classmethod
    def normalize_heading_path(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(part.strip() for part in value)
        if any(not part for part in normalized):
            raise ValueError("标题路径不能包含空标题")
        return normalized

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        paragraph_values = (self.paragraph_start, self.paragraph_end)
        if any(value is not None for value in paragraph_values) and any(
            value is None for value in paragraph_values
        ):
            raise ValueError("段落起止索引必须同时提供")
        if (
            self.paragraph_start is not None
            and self.paragraph_end is not None
            and self.paragraph_end < self.paragraph_start
        ):
            raise ValueError("段落结束索引不能小于起始索引")

        table_values = (self.table_index, self.row_start, self.row_end)
        if any(value is not None for value in table_values) and any(
            value is None for value in table_values
        ):
            raise ValueError("表格索引和行号范围必须同时提供")
        if (
            self.row_start is not None
            and self.row_end is not None
            and self.row_end < self.row_start
        ):
            raise ValueError("表格结束行号不能小于起始行号")
        return self

    @property
    def has_paragraph_range(self) -> bool:
        return self.paragraph_start is not None

    @property
    def has_table_range(self) -> bool:
        return self.table_index is not None


class KnowledgeChunk(KnowledgeModel):
    source_id: UUID
    source_sha256: Sha256
    normalized_source_sha256: Sha256
    chunk_id: NonEmptyText
    document_version: int = Field(ge=1)
    block_type: KnowledgeBlockType
    location: KnowledgeLocation
    raw_text: NonEmptyText
    normalized_text: NonEmptyText
    content_hash: Sha256
    content_role: KnowledgeContentRole
    reuse_policy: KnowledgeReusePolicy
    source_quality: KnowledgeSourceQuality
    tags: tuple[NonEmptyText, ...] = ()
    contains_numbers: bool = False
    contains_requirements: bool = False
    needs_ocr: bool = False
    needs_visual_parse: bool = False
    is_navigation: bool = False

    @field_validator("raw_text", "normalized_text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("知识块文本不能为空")
        return value

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(dict.fromkeys(tag.strip() for tag in value if tag.strip()))
        return normalized

    @model_validator(mode="after")
    def validate_location_and_role(self) -> Self:
        paragraph_blocks = {
            KnowledgeBlockType.PARAGRAPH,
            KnowledgeBlockType.HEADING,
            KnowledgeBlockType.NAVIGATION,
        }
        if self.block_type in paragraph_blocks:
            if not self.location.has_paragraph_range or self.location.has_table_range:
                raise ValueError("段落、标题和导航块只能使用段落位置")
        elif self.block_type is KnowledgeBlockType.TABLE_ROWS:
            if not self.location.has_table_range or self.location.has_paragraph_range:
                raise ValueError("表格块只能使用表格和行号位置")
        elif self.location.has_paragraph_range or self.location.has_table_range:
            raise ValueError("图像引用块只使用正文元素索引定位")

        expected_navigation = self.block_type is KnowledgeBlockType.NAVIGATION
        if self.is_navigation is not expected_navigation:
            raise ValueError("is_navigation 必须与 navigation 块类型一致")
        if self.is_navigation != (self.content_role is KnowledgeContentRole.NAVIGATION):
            raise ValueError("只有导航块可以使用 navigation 内容角色")
        if (self.needs_ocr or self.needs_visual_parse) and (
            self.block_type is not KnowledgeBlockType.IMAGE_REF
        ):
            raise ValueError("只有图像引用块可以标记 OCR 或视觉解析")
        return self

    @property
    def is_vectorizable(self) -> bool:
        return not (
            self.is_navigation
            or self.needs_ocr
            or self.needs_visual_parse
            or self.block_type is KnowledgeBlockType.IMAGE_REF
        )


class KnowledgeSnapshot(KnowledgeModel):
    schema_version: Literal["1.0"] = "1.0"
    index_revision: UUID
    created_at: datetime
    source: KnowledgeSource
    chunks: tuple[KnowledgeChunk, ...]

    @model_validator(mode="after")
    def validate_chunk_ownership(self) -> Self:
        chunk_ids: set[str] = set()
        for chunk in self.chunks:
            if chunk.chunk_id in chunk_ids:
                raise ValueError(f"重复的 chunk_id：{chunk.chunk_id}")
            chunk_ids.add(chunk.chunk_id)

            if chunk.source_id != self.source.source_id:
                raise ValueError(f"知识块 {chunk.chunk_id} 不属于当前源文档")
            if chunk.source_sha256 != self.source.source_sha256:
                raise ValueError(f"知识块 {chunk.chunk_id} 的原文件哈希不一致")
            if chunk.normalized_source_sha256 != self.source.normalized_source_sha256:
                raise ValueError(f"知识块 {chunk.chunk_id} 的标准化文件哈希不一致")
            if chunk.document_version != self.source.document_version:
                raise ValueError(f"知识块 {chunk.chunk_id} 的文档版本不一致")
        return self


__all__ = [
    "KnowledgeBlockType",
    "KnowledgeChunk",
    "KnowledgeContentRole",
    "KnowledgeLocation",
    "KnowledgeReusePolicy",
    "KnowledgeSnapshot",
    "KnowledgeSource",
    "KnowledgeSourceQuality",
]
