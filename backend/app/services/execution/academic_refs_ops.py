"""脚注、题注与引用相关操作。"""
from __future__ import annotations

import re

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.services.execution.context import DocCtx
from app.services.execution.errors import ExecuteError
from app.services.execution.primitives import insert_at
from app.services.ooxml import fields
from app.services.ooxml import footnotes

_SEQ_LABELS = {"Figure": "图 ", "Table": "表 "}


def op_insert_footnote(op, ctxs: dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    if not op.target.anchor:
        raise ExecuteError("insert_footnote 需要 target.anchor 指向正文段落")
    p_el = ctx.el(op.target.anchor)
    if p_el.tag != qn("w:p"):
        raise ExecuteError("insert_footnote 只能锚定正文段落")
    footnote_id = footnotes.next_footnote_id(ctx.tmp_path, ctx.doc.element)
    footnotes.append_footnote_reference(p_el, footnote_id)
    entry = footnotes.FootnoteEntry(footnote_id=footnote_id, text=op.text)
    ctx.add_package_update(lambda path, item=entry: footnotes.write_footnote_entries(path, [item]))


def op_insert_caption(op, ctxs: dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    if op.seq_name not in _SEQ_LABELS:
        raise ExecuteError(f"未知题注序列: {op.seq_name}")
    fields.set_update_fields(ctx.doc)
    p_el = OxmlElement("w:p")
    bookmark_id = None
    if op.bookmarkable:
        bookmark_id = _next_bookmark_id(ctx.doc.element)
        p_el.append(_bookmark_start(bookmark_id, _bookmark_name(op, bookmark_id)))
    p_el.append(_text_run(op.label or _SEQ_LABELS[op.seq_name]))
    for run in fields.build_seq_field_runs(op.seq_name):
        p_el.append(run)
    if op.caption_text.strip():
        p_el.append(_text_run(" " + op.caption_text.strip()))
    if bookmark_id is not None:
        p_el.append(_bookmark_end(bookmark_id))
    insert_at(ctx, op.target, [p_el])


def _next_bookmark_id(root) -> int:
    max_id = 0
    for tag in ("w:bookmarkStart", "w:bookmarkEnd"):
        for node in root.iter(qn(tag)):
            raw = node.get(qn("w:id"))
            if raw and raw.isdigit():
                max_id = max(max_id, int(raw))
    return max_id + 1


def _bookmark_name(op, bookmark_id: int) -> str:
    raw = (op.bookmark_name or "").strip()
    if not raw:
        raw = f"DocPilot_{op.seq_name}_{bookmark_id}"
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    if not cleaned or cleaned[0].isdigit():
        cleaned = "bm_" + cleaned
    return cleaned[:40]


def _bookmark_start(bookmark_id: int, name: str):
    node = OxmlElement("w:bookmarkStart")
    node.set(qn("w:id"), str(bookmark_id))
    node.set(qn("w:name"), name)
    return node


def _bookmark_end(bookmark_id: int):
    node = OxmlElement("w:bookmarkEnd")
    node.set(qn("w:id"), str(bookmark_id))
    return node


def _text_run(text: str):
    run = OxmlElement("w:r")
    node = OxmlElement("w:t")
    node.set(qn("xml:space"), "preserve")
    node.text = text
    run.append(node)
    return run
