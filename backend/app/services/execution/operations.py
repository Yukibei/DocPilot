"""EditPlan 单项操作实现。"""
from __future__ import annotations

from typing import Any, Dict, List

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.shared import Cm, Pt

from app.models.plan import ExecutionMode, PolishSpec
from app.services import header_footer
from app.services import llm
from app.services.execution import academic_refs_ops
from app.services.execution import formula_ops
from app.services.execution import header_footer_ops
from app.services.execution.context import DocCtx
from app.services.execution.errors import ExecuteError
from app.services.execution.primitives import (
    build_table_el,
    clean_insert_table_title,
    insert_at,
    new_paragraph,
    para_has_drawing,
    para_text,
    set_cell_text,
    set_para_text_keep_format,
)
from app.services.execution.resources import prepare_copied
from app.services.execution.table_ops import op_unmerge_table
from app.services.execution.tracked_ops import apply_tracked_operation
from app.services.ooxml import fields as ooxml_fields

_FORMAT_PRESETS: dict[str, tuple[str, float, float]] = {
    "business": ("宋体", 10.5, 1.5),
    "office": ("微软雅黑", 10.5, 1.3),
    "thesis": ("宋体", 12.0, 1.5),
}


def apply_operation(
    op,
    ctxs: Dict[str, DocCtx],
    warnings: List[str],
    index: int,
    execution_mode: ExecutionMode = "direct",
) -> None:
    if execution_mode == "tracked":
        apply_tracked_operation(op, ctxs, warnings, index)
        return
    if op.op == "copy_blocks":
        _op_copy_or_move(op, ctxs, warnings, move=False)
    elif op.op == "move_blocks":
        _op_copy_or_move(op, ctxs, warnings, move=True)
    elif op.op == "delete_blocks":
        _op_delete(op, ctxs)
    elif op.op == "polish_text":
        _op_polish(op, ctxs, warnings)
    elif op.op == "replace_text":
        count = _op_replace_text(op, ctxs)
        if count == 0:
            warnings.append(f"操作#{index + 1} 未找到「{op.find}」，未做替换")
    elif op.op == "insert_paragraphs":
        _op_insert_paragraphs(op, ctxs)
    elif op.op == "insert_image":
        _op_insert_image(op, ctxs)
    elif op.op == "insert_table":
        _op_insert_table(op, ctxs)
    elif op.op == "insert_toc":
        _op_insert_toc(op, ctxs)
    elif op.op == "insert_formula":
        formula_ops.op_insert_formula(op, ctxs)
    elif op.op == "insert_footnote":
        academic_refs_ops.op_insert_footnote(op, ctxs)
    elif op.op == "insert_caption":
        academic_refs_ops.op_insert_caption(op, ctxs)
    elif op.op == "text_to_table":
        _op_text_to_table(op, ctxs)
    elif op.op == "table_to_text":
        _op_table_to_text(op, ctxs)
    elif op.op == "update_cells":
        _op_update_cells(op, ctxs)
    elif op.op == "unmerge_table":
        op_unmerge_table(op, ctxs)
    elif op.op == "apply_format_preset":
        _op_apply_format_preset(op, ctxs)
    else:
        raise ExecuteError(f"未实现的操作: {op.op}")


def _op_copy_or_move(op, ctxs: Dict[str, DocCtx], warnings: List[str], move: bool) -> None:
    src_ctx = ctxs[op.source.file_id]
    dst_ctx = ctxs[op.target.file_id]
    src_els = src_ctx.range_els(op.source.start, op.source.end)
    copies = prepare_copied(src_ctx.doc, dst_ctx.doc, src_els, warnings)
    insert_at(dst_ctx, op.target, copies)
    if getattr(op, "polish", None) and op.polish.enabled:
        _polish_paragraph_els(_collect_paragraph_els(copies), op.polish, warnings)
    if move:
        for el in src_els:
            el.getparent().remove(el)


def _op_delete(op, ctxs: Dict[str, DocCtx]) -> None:
    for el in ctxs[op.source.file_id].range_els(op.source.start, op.source.end):
        el.getparent().remove(el)


def _op_polish(op, ctxs: Dict[str, DocCtx], warnings: List[str]) -> None:
    els = ctxs[op.source.file_id].range_els(op.source.start, op.source.end)
    p_els = _collect_paragraph_els(els)
    if not p_els:
        raise ExecuteError("润色范围内没有可编辑的段落（表格请用 update_cells）")
    _polish_paragraph_els(p_els, PolishSpec(enabled=True, instruction=op.instruction), warnings)


def _op_replace_text(op, ctxs: Dict[str, DocCtx]) -> int:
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
        set_para_text_keep_format(p, replaced)
        count += take
    if count < limit:
        count += header_footer_ops.replace_text(ctx.doc, op.find, op.replace, limit - count)
    return count


def _op_insert_paragraphs(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    ppr_src = _paragraph_style_source(ctx, op.style_like)
    if op.target.anchor and header_footer.is_header_footer_id(op.target.anchor):
        header_footer_ops.insert_paragraphs(
            ctx.doc, op.target.anchor, op.target.position, op.texts, ppr_src
        )
        return
    insert_at(ctx, op.target, [new_paragraph(t, ppr_src) for t in op.texts])


def _op_insert_image(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    image_path = ctx.asset_path(op.asset_id)
    if not image_path.exists():
        raise ExecuteError(f"图片文件不存在: {op.asset_id}")
    paragraph = ctx.doc.add_paragraph()
    paragraph.add_run().add_picture(str(image_path), width=Cm(op.width_cm))
    image_el = paragraph._p
    image_el.getparent().remove(image_el)
    new_els = [image_el]
    if op.caption and op.caption.strip():
        new_els.append(new_paragraph(op.caption.strip()))
    insert_at(ctx, op.target, new_els)


def _op_insert_table(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    new_els = []
    title = clean_insert_table_title(op.title)
    if title:
        new_els.append(new_paragraph(title))
    new_els.append(build_table_el(ctx.doc, op.cells, op.header))
    insert_at(ctx, op.target, new_els)


def _op_insert_toc(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    ooxml_fields.set_update_fields(ctx.doc)
    toc = ooxml_fields.build_toc_sdt(title=op.title, levels=op.levels)
    insert_at(ctx, op.target, [toc])


def _op_text_to_table(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.source.file_id]
    src_els = ctx.range_els(op.source.start, op.source.end)
    tbl_el = build_table_el(ctx.doc, op.cells, op.header)
    src_els[0].addprevious(tbl_el)
    tbl_el.addnext(new_paragraph(""))
    for el in src_els:
        el.getparent().remove(el)


def _op_table_to_text(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.file_id]
    tbl_el = ctx.el(op.table)
    if tbl_el.tag != qn("w:tbl"):
        raise ExecuteError(f"{op.table} 不是表格块")
    ref = tbl_el
    for text in op.texts:
        p = new_paragraph(text)
        ref.addnext(p)
        ref = p
    tbl_el.getparent().remove(tbl_el)


def _op_update_cells(op, ctxs: Dict[str, DocCtx]) -> None:
    ctx = ctxs[op.file_id]
    tbl_el = ctx.el(op.table)
    if tbl_el.tag != qn("w:tbl"):
        raise ExecuteError(f"{op.table} 不是表格块")
    table = Table(tbl_el, ctx.doc)
    n_rows, n_cols = len(table.rows), len(table.columns)
    for update in op.updates:
        if update.row >= n_rows or update.col >= n_cols:
            raise ExecuteError(
                f"单元格({update.row},{update.col})越界，表格为 {n_rows}×{n_cols}"
            )
        set_cell_text(table.cell(update.row, update.col), update.text)


def _op_apply_format_preset(op, ctxs: Dict[str, DocCtx]) -> None:
    preset = _FORMAT_PRESETS.get(op.preset)
    if preset is None:
        raise ExecuteError(f"未知格式预设: {op.preset}")
    font_name, font_size, line_spacing = preset
    if op.override is not None:  # 模板分析场景：用模板实测参数覆盖预设
        font_name = op.override.font or font_name
        font_size = op.override.size_pt or font_size
        line_spacing = op.override.line_spacing or line_spacing
    ctx = ctxs[op.source.file_id]
    p_els = _collect_all_paragraph_els(ctx.range_els(op.source.start, op.source.end))
    if not p_els:
        raise ExecuteError("格式预设范围内没有段落")
    for p_el in p_els:
        paragraph = Paragraph(p_el, ctx.doc)
        paragraph.paragraph_format.line_spacing = line_spacing
        paragraph.paragraph_format.space_after = Pt(0)
        for run in paragraph.runs:
            run.font.name = font_name
            run.font.size = Pt(font_size)
            rpr = run._element.get_or_add_rPr()
            rfonts = rpr.rFonts
            if rfonts is None:
                rfonts = OxmlElement("w:rFonts")
                rpr.append(rfonts)
            rfonts.set(qn("w:eastAsia"), font_name)


def _polish_paragraph_els(
    p_els: List[Any],
    spec: PolishSpec,
    warnings: List[str],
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
            set_para_text_keep_format(p, new_text)


def _collect_paragraph_els(els: List[Any]) -> List[Any]:
    return [el for el in els if el.tag == qn("w:p")]


def _collect_all_paragraph_els(els: List[Any]) -> List[Any]:
    p_els: List[Any] = []
    for el in els:
        if el.tag == qn("w:p"):
            p_els.append(el)
        elif el.tag == qn("w:tbl"):
            p_els.extend(el.iter(qn("w:p")))
    return p_els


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
