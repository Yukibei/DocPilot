"""复杂表格结构分析：合并单元格与嵌套表格检测。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from docx.oxml.ns import qn

from app.models.document import MergedRegion


@dataclass(frozen=True)
class TableAnalysis:
    merged_regions: list[MergedRegion]
    has_nested_tables: bool


@dataclass
class _ActiveMerge:
    top: int
    left: int
    bottom: int
    right: int


def analyze_table(tbl_el: Any) -> TableAnalysis:
    merged_regions: list[MergedRegion] = []
    active_vertical: dict[int, _ActiveMerge] = {}

    for row_idx, tr in enumerate(tbl_el.findall(qn("w:tr"))):
        col = 0
        continued: set[int] = set()
        restarted: set[int] = set()
        for tc in tr.findall(qn("w:tc")):
            span = _grid_span(tc)
            if span > 1:
                merged_regions.append(_region(row_idx, col, row_idx + 1, col + span))

            v_merge = _vmerge_state(tc)
            if v_merge == "restart":
                active_vertical[col] = _ActiveMerge(row_idx, col, row_idx + 1, col + span)
                restarted.add(col)
            elif v_merge == "continue":
                active = active_vertical.get(col)
                if active is None:
                    active = _ActiveMerge(row_idx - 1 if row_idx else 0, col, row_idx, col + span)
                    active_vertical[col] = active
                active.bottom = row_idx + 1
                active.right = max(active.right, col + span)
                continued.add(col)

            col += span

        stale = [
            key for key, active in active_vertical.items()
            if active.top < row_idx and key not in continued and key not in restarted
        ]
        for key in stale:
            _append_vertical_region(merged_regions, active_vertical.pop(key))

    for active in active_vertical.values():
        _append_vertical_region(merged_regions, active)

    return TableAnalysis(
        merged_regions=_dedupe_regions(merged_regions),
        has_nested_tables=_has_nested_tables(tbl_el),
    )


def _grid_span(tc: Any) -> int:
    node = tc.find(qn("w:tcPr") + "/" + qn("w:gridSpan"))
    if node is None:
        return 1
    try:
        return max(1, int(node.get(qn("w:val")) or "1"))
    except ValueError:
        return 1


def _vmerge_state(tc: Any) -> str | None:
    node = tc.find(qn("w:tcPr") + "/" + qn("w:vMerge"))
    if node is None:
        return None
    value = node.get(qn("w:val"))
    return "restart" if value == "restart" else "continue"


def _append_vertical_region(regions: list[MergedRegion], active: _ActiveMerge) -> None:
    if active.bottom - active.top > 1:
        regions.append(_region(active.top, active.left, active.bottom, active.right))


def _region(top: int, left: int, bottom: int, right: int) -> MergedRegion:
    return MergedRegion(top=top, left=left, bottom=bottom, right=right)


def _dedupe_regions(regions: list[MergedRegion]) -> list[MergedRegion]:
    seen: set[tuple[int, int, int, int]] = set()
    out: list[MergedRegion] = []
    for region in regions:
        key = (region.top, region.left, region.bottom, region.right)
        if key in seen:
            continue
        seen.add(key)
        out.append(region)
    return out


def _has_nested_tables(tbl_el: Any) -> bool:
    for tc in tbl_el.findall(".//" + qn("w:tc")):
        if any(child.tag == qn("w:tbl") for child in tc.iterchildren()):
            return True
    return False
