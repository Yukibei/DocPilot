"""表格专用执行操作。"""
from __future__ import annotations

import copy
from typing import Any

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.services.execution.context import DocCtx
from app.services.execution.errors import ExecuteError


def op_unmerge_table(op: Any, ctxs: dict[str, DocCtx]) -> None:
    ctx = ctxs[op.file_id]
    tbl_el = ctx.el(op.table)
    if tbl_el.tag != qn("w:tbl"):
        raise ExecuteError(f"{op.table} 不是表格块")
    unmerge_table(tbl_el)


def unmerge_table(tbl_el: Any) -> int:
    """拆开 w:gridSpan/w:vMerge 合并。

    文本分配规则：原合并区域左上角单元格保留原文本，新增拆分单元格为空。
    """
    changed = 0
    for tr in tbl_el.findall(qn("w:tr")):
        for tc in list(tr.findall(qn("w:tc"))):
            span = _grid_span(tc)
            if _remove_merge_props(tc):
                changed += 1
            if span > 1:
                ref = tc
                for _ in range(span - 1):
                    new_tc = _empty_cell_like(tc)
                    ref.addnext(new_tc)
                    ref = new_tc
                    changed += 1
    return changed


def _grid_span(tc: Any) -> int:
    node = tc.find(qn("w:tcPr") + "/" + qn("w:gridSpan"))
    if node is None:
        return 1
    try:
        return max(1, int(node.get(qn("w:val")) or "1"))
    except ValueError:
        return 1


def _remove_merge_props(tc: Any) -> bool:
    tc_pr = tc.find(qn("w:tcPr"))
    if tc_pr is None:
        return False
    changed = False
    for tag in (qn("w:gridSpan"), qn("w:vMerge")):
        for node in list(tc_pr.findall(tag)):
            tc_pr.remove(node)
            changed = True
    return changed


def _empty_cell_like(tc: Any) -> Any:
    new_tc = OxmlElement("w:tc")
    tc_pr = tc.find(qn("w:tcPr"))
    if tc_pr is not None:
        new_tc.append(copy.deepcopy(tc_pr))
    new_tc.append(OxmlElement("w:p"))
    return new_tc
