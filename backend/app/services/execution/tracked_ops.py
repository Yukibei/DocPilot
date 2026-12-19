"""Track Changes 模式下的操作实现。"""
from __future__ import annotations

from typing import Any, Dict, List

from docx.oxml.ns import qn
from docx.table import Table

from app.models.plan import PolishSpec
from app.services import header_footer
from app.services import llm
from app.services.execution import header_footer_ops
from app.services.execution.context import DocCtx
from app.services.execution.errors import ExecuteError
from app.services.execution.primitives import (
    insert_at,
    new_tracked_paragraph,
    next_revision_id,
    para_has_drawing,
    para_text,
    set_cell_text_tracked,
    set_para_deleted_tracked,
    set_para_text_tracked,
)

_TRACKED_OPS = {
    "replace_text",
    "insert_paragraphs",
    "polish_text",
    "delete_blocks",
    "update_cells",
}


def apply_tracked_operation(
    op,
    ctxs: Dict[str, DocCtx],
    warnings: List[str],
    index: int,
) -> None:
    if op.op not in _TRACKED_OPS:
        raise ExecuteError(
            "Track Changes 模式暂只支持 replace_text、insert_paragraphs、polish_text、"
            "delete_blocks(仅段落块)、update_cells；"
            f"操作#{index + 1}({op.op}) 请改用 direct 模式或拆成文本类计划",
            index,
        )
    if op.op == "replace_text":
        count = _op_replace_text_tracked(op, ctxs)
        if count == 0:
            warnings.append(f"操作#{index + 1} 未找到「{op.find}」，未做替换")
    elif op.op == "insert_paragraphs":
        _op_insert_paragraphs_tracked(op, ctxs)
    elif op.op == "polish_text":
        _op_polish_tracked(op, ctxs, warnings)
    elif op.op == "delete_blocks":
        _op_delete_blocks_tracked(op, ctxs)
    elif op.op == "update_cells":
        _op_update_cells_tracked(op, ctxs)


def _op_replace_text_tracked(op, ctxs: Dict[str, DocCtx]) -> int:
    ctx = ctxs[op.file_id]
    count = 0
    limit = op.max_count or 10**9
    for p in ctx.doc.element.body.iter(qn("w:p")):
        if count >= limit:
            break
        full = para_text(p)
        if op.find not in full:
            continue
        occurrences = full.count(op.find)
        take = min(occurrences, limit - count)
        replaced = full.replace(op.find, op.replace, take)
        if para_has_drawing(p):
            continue
        set_para_text_tracked(p, replaced, next_revision_id(ctx.doc))
        count += take
    if count < limit:
        count += header_footer_ops.replace_text_tracked(
            ctx.doc, op.find, op.replace, limit - count, next_revision_id(ctx.doc)
        )
    return count


def _op_insert_paragraphs_tracked(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    ppr_src = _paragraph_style_source(ctx, op.style_like)
    start_id = next_revision_id(ctx.doc)
    if op.target.anchor and header_footer.is_header_footer_id(op.target.anchor):
        header_footer_ops.insert_paragraphs_tracked(
            ctx.doc, op.target.anchor, op.target.position, op.texts, ppr_src, start_id
        )
        return
    insert_at(ctx, op.target, [
        new_tracked_paragraph(text, ppr_src, start_id + i)
        for i, text in enumerate(op.texts)
    ])


def _op_polish_tracked(op, ctxs: Dict[str, DocCtx], warnings: List[str]) -> None:
    els = ctxs[op.source.file_id].range_els(op.source.start, op.source.end)
    p_els = [el for el in els if el.tag == qn("w:p")]
    if not p_els:
        raise ExecuteError("润色范围内没有可编辑的段落（表格请用 update_cells）")
    _polish_paragraph_els(
        p_els,
        PolishSpec(enabled=True, instruction=op.instruction),
        warnings,
        ctxs[op.source.file_id].doc,
    )


def _op_delete_blocks_tracked(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.source.file_id]
    els = ctx.range_els(op.source.start, op.source.end)
    non_paragraph = [el for el in els if el.tag != qn("w:p")]
    if non_paragraph:
        raise ExecuteError(
            "Track Changes 模式下 delete_blocks 目前只支持段落块；"
            "表格块删除属于结构操作，暂不能安全标记为 Word 修订"
        )
    drawing_paras = [el for el in els if para_has_drawing(el)]
    if drawing_paras:
        raise ExecuteError("Track Changes 模式下 delete_blocks 暂不支持包含图片/对象的段落")
    start_id = next_revision_id(ctx.doc)
    for offset, p_el in enumerate(els):
        set_para_deleted_tracked(p_el, start_id + offset)


def _op_update_cells_tracked(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.file_id]
    tbl_el = ctx.el(op.table)
    if tbl_el.tag != qn("w:tbl"):
        raise ExecuteError(f"{op.table} 不是表格块")
    table = Table(tbl_el, ctx.doc)
    n_rows, n_cols = len(table.rows), len(table.columns)
    cells = []
    for update in op.updates:
        if update.row < 0 or update.col < 0 or update.row >= n_rows or update.col >= n_cols:
            raise ExecuteError(
                f"单元格({update.row},{update.col})越界，表格为 {n_rows}×{n_cols}"
            )
        cell = table.cell(update.row, update.col)
        if any(para_has_drawing(p._p) for p in cell.paragraphs):
            raise ExecuteError(
                f"单元格({update.row},{update.col})包含图片/对象，暂不能安全标记为修订"
            )
        cells.append((cell, update.text))
    start_id = next_revision_id(ctx.doc)
    for offset, (cell, text) in enumerate(cells):
        set_cell_text_tracked(cell, text, start_id + offset)


def _polish_paragraph_els(
    p_els: List[Any],
    spec: PolishSpec,
    warnings: List[str],
    tracked_doc,
) -> None:
    if not spec or not spec.enabled:
        return
    texts: List[str] = []
    editable: List[bool] = []
    for p in p_els:
        text = para_text(p)
        can_edit = bool(text.strip()) and not para_has_drawing(p)
        editable.append(can_edit)
        texts.append(text if can_edit else "")
    if not any(editable):
        return
    polished = llm.polish_texts(texts, spec.instruction)
    for p, can_edit, new_text in zip(p_els, editable, polished):
        if can_edit and new_text.strip():
            set_para_text_tracked(p, new_text, next_revision_id(tracked_doc))


def _paragraph_style_source(ctx: DocCtx, block_id: str | None):
    if not block_id:
        return None
    if header_footer.is_header_footer_id(block_id):
        like_el = header_footer.find_header_footer_paragraph(ctx.doc, block_id)
    else:
        like_el = ctx.el(block_id)
    if like_el.tag == qn("w:p"):
        return like_el.find(qn("w:pPr"))
    return None
