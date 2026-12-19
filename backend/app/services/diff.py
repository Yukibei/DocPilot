"""版本 diff 服务：为前端红绿变更预览提供文本级块差异。"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from app.models.document import (
    BlockKind,
    DiffAdded,
    DiffChanged,
    DiffItem,
    DiffRemoved,
    DiffStats,
    DiffUnchanged,
    VersionDiff,
)
from app.services.parser import iter_body_blocks, parse_document
from app.services.store import FileEntry


DiffBlock = tuple[str, BlockKind, str]


def build_version_diff_model(
    entry: FileEntry,
    file_id: str,
    old_version: int,
    new_version: int,
) -> VersionDiff:
    """返回两个版本之间的块级文本 diff。

    表格会纳入单元格文本，而不只是比较行列数，便于发现表格内容修改。
    """
    old_docx = entry.docx_path(old_version)
    new_docx = entry.docx_path(new_version)

    _ensure_parsed(entry, file_id, old_version, old_docx)
    _ensure_parsed(entry, file_id, new_version, new_docx)

    old_blocks = _diff_blocks(old_docx)
    new_blocks = _diff_blocks(new_docx)
    old_texts = [text for _, _, text in old_blocks]
    new_texts = [text for _, _, text in new_blocks]

    matcher = difflib.SequenceMatcher(None, old_texts, new_texts, autojunk=False)
    items: list[DiffItem] = []
    stats = DiffStats()

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            _append_equal(items, old_blocks, new_blocks, old_texts, i1, i2, j1)
        elif tag == "replace":
            _append_replace(items, stats, old_blocks[i1:i2], new_blocks[j1:j2])
        elif tag == "insert":
            _append_insert(items, stats, new_blocks, new_texts, j1, j2)
        elif tag == "delete":
            _append_delete(items, stats, old_blocks, old_texts, i1, i2)

    return VersionDiff(items=items, stats=stats)


def build_version_diff(
    entry: FileEntry,
    file_id: str,
    old_version: int,
    new_version: int,
) -> dict[str, object]:
    return build_version_diff_model(entry, file_id, old_version, new_version).model_dump()


def _ensure_parsed(entry: FileEntry, file_id: str, version: int, path: Path) -> None:
    if version not in entry.parse_cache:
        entry.parse_cache[version] = parse_document(str(path), file_id, entry.name)


def _diff_blocks(path: Path) -> list[DiffBlock]:
    doc = Document(str(path))
    blocks: list[DiffBlock] = []
    for index, (kind, el) in enumerate(iter_body_blocks(doc)):
        block_id = f"blk_{index}"
        if kind == "tbl":
            text = _table_text(el)
        else:
            text = Paragraph(el, doc).text.strip()
        blocks.append((block_id, kind, _compact(text)))
    return blocks


def _table_text(tbl_el) -> str:
    rows = []
    for tr in tbl_el.findall(qn("w:tr")):
        cells = [_cell_text(tc, 120) for tc in tr.findall(qn("w:tc"))]
        rows.append(" | ".join(cells))
    return "[表格]\n" + "\n".join(rows)


def _cell_text(tc_el, limit: int) -> str:
    text = "".join(t.text or "" for t in tc_el.iter(qn("w:t")))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _compact(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _clip(text: str, limit: int = 500) -> str:
    return text[:limit] + ("..." if len(text) > limit else "")


def _append_equal(
    items: list[DiffItem],
    old_blocks: list[DiffBlock],
    new_blocks: list[DiffBlock],
    old_texts: list[str],
    start: int,
    end: int,
    new_start: int,
) -> None:
    for old_index in range(start, end):
        new_index = new_start + (old_index - start)
        items.append(
            DiffUnchanged(
                block_id=new_blocks[new_index][0],
                block_kind=new_blocks[new_index][1],
                old_block_id=old_blocks[old_index][0],
                text=_clip(old_texts[old_index], 220),
            )
        )


def _append_replace(
    items: list[DiffItem],
    stats: DiffStats,
    old_slice: list[DiffBlock],
    new_slice: list[DiffBlock],
) -> None:
    for index in range(max(len(old_slice), len(new_slice))):
        if index < len(old_slice) and index < len(new_slice):
            items.append(
                DiffChanged(
                    block_id=new_slice[index][0],
                    block_kind=new_slice[index][1],
                    old_block_id=old_slice[index][0],
                    old_text=_clip(old_slice[index][2]),
                    new_text=_clip(new_slice[index][2]),
                )
            )
            stats.changed += 1
        elif index < len(new_slice):
            _add_insert_item(items, stats, new_slice[index])
        else:
            _add_delete_item(items, stats, old_slice[index])


def _append_insert(
    items: list[DiffItem],
    stats: DiffStats,
    new_blocks: list[DiffBlock],
    new_texts: list[str],
    start: int,
    end: int,
) -> None:
    for index in range(start, end):
        block_id, block_kind, _ = new_blocks[index]
        items.append(
            DiffAdded(block_id=block_id, block_kind=block_kind, text=_clip(new_texts[index]))
        )
        stats.added += 1


def _append_delete(
    items: list[DiffItem],
    stats: DiffStats,
    old_blocks: list[DiffBlock],
    old_texts: list[str],
    start: int,
    end: int,
) -> None:
    for index in range(start, end):
        block_id, block_kind, _ = old_blocks[index]
        items.append(
            DiffRemoved(block_id=block_id, block_kind=block_kind, text=_clip(old_texts[index]))
        )
        stats.removed += 1


def _add_insert_item(items: list[DiffItem], stats: DiffStats, block: DiffBlock) -> None:
    items.append(DiffAdded(block_id=block[0], block_kind=block[1], text=_clip(block[2])))
    stats.added += 1


def _add_delete_item(items: list[DiffItem], stats: DiffStats, block: DiffBlock) -> None:
    items.append(DiffRemoved(block_id=block[0], block_kind=block[1], text=_clip(block[2])))
    stats.removed += 1
