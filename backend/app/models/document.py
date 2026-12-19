"""文档解析与版本 Diff 的边界模型。"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

BlockKind = Literal["p", "tbl"]


class OutlineNode(BaseModel):
    id: str
    title: str
    level: int
    children: list["OutlineNode"] = Field(default_factory=list)


class ParagraphBlock(BaseModel):
    id: str
    kind: Literal["p"] = "p"
    style: str
    level: int | None = None
    text: str
    part: Literal["body", "header_footer"] = "body"
    section: int | None = None
    hf_type: Literal["header", "footer", "first_page_header", "first_page_footer"] | None = None


class MergedRegion(BaseModel):
    top: int
    left: int
    bottom: int
    right: int


class TableBlock(BaseModel):
    id: str
    kind: Literal["tbl"] = "tbl"
    rows: int
    cols: int
    preview: list[list[str]] = Field(default_factory=list)
    merged_regions: list[MergedRegion] = Field(default_factory=list)
    has_nested_tables: bool = False


DocumentBlock = Annotated[ParagraphBlock | TableBlock, Field(discriminator="kind")]


class ParsedDocument(BaseModel):
    file_id: str
    name: str
    block_count: int
    blocks: list[DocumentBlock]
    outline: list[OutlineNode] = Field(default_factory=list)


class DiffStats(BaseModel):
    added: int = 0
    removed: int = 0
    changed: int = 0


class DiffUnchanged(BaseModel):
    kind: Literal["unchanged"] = "unchanged"
    block_id: str
    block_kind: BlockKind
    old_block_id: str
    text: str


class DiffAdded(BaseModel):
    kind: Literal["added"] = "added"
    block_id: str
    block_kind: BlockKind
    text: str


class DiffRemoved(BaseModel):
    kind: Literal["removed"] = "removed"
    block_id: str
    block_kind: BlockKind
    text: str


class DiffChanged(BaseModel):
    kind: Literal["changed"] = "changed"
    block_id: str
    block_kind: BlockKind
    old_block_id: str
    old_text: str
    new_text: str


DiffItem = Annotated[
    DiffUnchanged | DiffAdded | DiffRemoved | DiffChanged,
    Field(discriminator="kind"),
]


class VersionDiff(BaseModel):
    items: list[DiffItem] = Field(default_factory=list)
    stats: DiffStats = Field(default_factory=DiffStats)
