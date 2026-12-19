"""知识库确定性切片阶段的强类型结果。"""
from __future__ import annotations

from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.modules.knowledge.schemas import KnowledgeBlockType


NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NonEmptyText = Annotated[str, StringConstraints(min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class ChunkModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ChunkingSettings(ChunkModel):
    paragraph_target_characters: int = Field(default=420, ge=100, le=2000)
    paragraph_max_characters: int = Field(default=520, ge=100, le=3000)
    paragraph_overlap_characters: int = Field(default=80, ge=0, le=500)
    table_max_data_rows: int = Field(default=6, ge=1, le=50)
    table_warning_characters: int = Field(default=1200, ge=200, le=5000)

    @model_validator(mode="after")
    def validate_paragraph_window(self) -> Self:
        if self.paragraph_target_characters > self.paragraph_max_characters:
            raise ValueError("段落目标长度不能超过硬上限")
        if self.paragraph_overlap_characters >= self.paragraph_target_characters:
            raise ValueError("段落重叠长度必须小于目标长度")
        return self


class ChunkCandidateBase(ChunkModel):
    chunk_id: Sha256
    normalized_source_sha256: Sha256
    heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    normalized_heading_path: tuple[NonBlankText, ...] = Field(min_length=1)
    element_start_index: int = Field(ge=0)
    element_end_index: int = Field(ge=0)
    raw_text: str
    normalized_text: NonEmptyText
    content_hash: Sha256
    is_navigation: bool
    is_oversized: bool

    @field_validator("raw_text")
    @classmethod
    def reject_blank_raw_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("切片原文不能为空")
        return value

    @field_validator("normalized_text")
    @classmethod
    def reject_blank_normalized_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("切片归一化文本不能为空")
        return value

    @model_validator(mode="after")
    def validate_common_fields(self) -> Self:
        if self.element_end_index < self.element_start_index:
            raise ValueError("正文元素结束索引不能小于起始索引")
        actual_hash = sha256(self.normalized_text.encode("utf-8")).hexdigest()
        if self.content_hash != actual_hash:
            raise ValueError("content_hash 必须等于 normalized_text 的 SHA-256")
        return self


class ParagraphChunkCandidate(ChunkCandidateBase):
    block_type: Literal[
        KnowledgeBlockType.PARAGRAPH,
        KnowledgeBlockType.NAVIGATION,
    ]
    paragraph_start: int = Field(ge=0)
    paragraph_end: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_paragraph_location(self) -> Self:
        if self.paragraph_end < self.paragraph_start:
            raise ValueError("段落结束索引不能小于起始索引")
        expected_navigation = self.block_type is KnowledgeBlockType.NAVIGATION
        if self.is_navigation is not expected_navigation:
            raise ValueError("导航块类型必须与 is_navigation 一致")
        return self


class TableChunkCandidate(ChunkCandidateBase):
    block_type: Literal[KnowledgeBlockType.TABLE_ROWS] = KnowledgeBlockType.TABLE_ROWS
    table_index: int = Field(ge=0)
    header_row_index: int | None = Field(default=None, ge=0)
    row_start: int = Field(ge=0)
    row_end: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_table_location(self) -> Self:
        if self.row_end < self.row_start:
            raise ValueError("表格结束行号不能小于起始行号")
        if self.header_row_index is not None and self.header_row_index >= self.row_start:
            raise ValueError("重复表头行必须位于数据行之前")
        return self


ChunkCandidate = Annotated[
    ParagraphChunkCandidate | TableChunkCandidate,
    Field(discriminator="block_type"),
]


class ChunkingSummary(ChunkModel):
    input_cleaned_block_count: int = Field(ge=0)
    chunk_count: int = Field(ge=0)
    paragraph_chunk_count: int = Field(ge=0)
    table_chunk_count: int = Field(ge=0)
    navigation_chunk_count: int = Field(ge=0)
    skipped_heading_count: int = Field(ge=0)
    skipped_media_only_count: int = Field(ge=0)
    empty_table_count: int = Field(ge=0)
    oversized_chunk_count: int = Field(ge=0)


class ChunkedSourceDocument(ChunkModel):
    normalized_filename: NonBlankText
    normalized_source_sha256: Sha256
    settings: ChunkingSettings
    chunks: tuple[ChunkCandidate, ...]
    summary: ChunkingSummary

    @model_validator(mode="after")
    def validate_summary_and_ownership(self) -> Self:
        chunk_ids = tuple(chunk.chunk_id for chunk in self.chunks)
        if len(chunk_ids) != len(set(chunk_ids)):
            raise ValueError("chunk_id 必须唯一")
        if any(
            chunk.normalized_source_sha256 != self.normalized_source_sha256
            for chunk in self.chunks
        ):
            raise ValueError("切片不属于当前标准化文档")

        for chunk in self.chunks:
            if isinstance(chunk, ParagraphChunkCandidate):
                if len(chunk.normalized_text) > self.settings.paragraph_max_characters:
                    raise ValueError("普通正文切片超过硬上限")
                if chunk.is_oversized:
                    raise ValueError("普通正文切片不允许标记为 oversized")
                continue

            data_row_count = chunk.row_end - chunk.row_start + 1
            if data_row_count > self.settings.table_max_data_rows:
                raise ValueError("表格切片数据行数超过上限")
            expected_oversized = (
                len(chunk.normalized_text) > self.settings.table_warning_characters
            )
            if chunk.is_oversized is not expected_oversized:
                raise ValueError("表格切片 oversized 标记与实际长度不一致")

        if self.summary.chunk_count != len(self.chunks):
            raise ValueError("chunk_count 与切片数量不一致")

        paragraph_count = sum(
            isinstance(chunk, ParagraphChunkCandidate) for chunk in self.chunks
        )
        table_count = sum(
            isinstance(chunk, TableChunkCandidate) for chunk in self.chunks
        )
        navigation_count = sum(chunk.is_navigation for chunk in self.chunks)
        oversized_count = sum(chunk.is_oversized for chunk in self.chunks)
        if self.summary.paragraph_chunk_count != paragraph_count:
            raise ValueError("段落切片统计不一致")
        if self.summary.table_chunk_count != table_count:
            raise ValueError("表格切片统计不一致")
        if self.summary.navigation_chunk_count != navigation_count:
            raise ValueError("导航切片统计不一致")
        if self.summary.oversized_chunk_count != oversized_count:
            raise ValueError("超长切片统计不一致")
        return self


__all__ = [
    "ChunkCandidate",
    "ChunkCandidateBase",
    "ChunkedSourceDocument",
    "ChunkingSettings",
    "ChunkingSummary",
    "ParagraphChunkCandidate",
    "TableChunkCandidate",
]
