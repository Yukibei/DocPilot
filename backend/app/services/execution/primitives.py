"""底层 Word XML 编辑原语。"""
from __future__ import annotations

import copy as _copy
import difflib
import re
from datetime import datetime, timezone
from typing import Any, List

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.models.plan import Target
from app.services.execution.context import DocCtx
from app.services.execution.errors import ExecuteError


def body_of(doc):
    return doc.element.body


def insert_at(target_ctx: DocCtx, target: Target, new_els: List[Any]) -> None:
    body = body_of(target_ctx.doc)
    pos = target.position
    if pos == "doc_start":
        first = next(iter(body.iterchildren()), None)
        for el in new_els:
            if first is not None:
                first.addprevious(el)
            else:
                body.append(el)
    elif pos == "doc_end":
        sect = body.find(qn("w:sectPr"))
        for el in new_els:
            if sect is not None:
                sect.addprevious(el)
            else:
                body.append(el)
    else:
        anchor = target_ctx.el(target.anchor)
        if pos == "before":
            for el in new_els:
                anchor.addprevious(el)
        elif pos == "after":
            ref = anchor
            for el in new_els:
                ref.addnext(el)
                ref = el
        elif pos == "replace":
            for el in new_els:
                anchor.addprevious(el)
            anchor.getparent().remove(anchor)
        else:
            raise ExecuteError(f"未知 position: {pos}")


def new_paragraph(text: str, ppr_src=None):
    p = OxmlElement("w:p")
    if ppr_src is not None:
        p.append(_copy.deepcopy(ppr_src))
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    p.append(r)
    return p


def new_tracked_paragraph(
    text: str,
    ppr_src=None,
    revision_id: int = 1,
    author: str = "DocPilot-AI",
) -> Any:
    p = OxmlElement("w:p")
    if ppr_src is not None:
        p.append(_copy.deepcopy(ppr_src))
    ins = _revision_el("w:ins", revision_id, author)
    ins.append(_text_run(text))
    p.append(ins)
    return p


def enable_track_revisions(doc) -> None:
    settings = doc.settings._element
    if settings.find(qn("w:trackRevisions")) is None:
        settings.append(OxmlElement("w:trackRevisions"))


def next_revision_id(doc) -> int:
    max_id = 0
    for el in doc.element.iter():
        if el.tag not in {qn("w:ins"), qn("w:del")}:
            continue
        raw = el.get(qn("w:id"))
        if raw and raw.isdigit():
            max_id = max(max_id, int(raw))
    return max_id + 1


def set_para_text_tracked(
    p_el,
    text: str,
    revision_id: int,
    author: str = "DocPilot-AI",
) -> None:
    """把段落改写为可审阅修订，保留段落属性和首 run 样式。"""
    old_text = para_text(p_el)
    if old_text == text:
        return
    rpr_src = _first_run_pr(p_el)
    _clear_paragraph_content(p_el)
    for kind, token in _diff_tokens(old_text, text):
        if not token:
            continue
        if kind == "equal":
            p_el.append(_text_run(token, rpr_src))
        elif kind == "delete":
            delete = _revision_el("w:del", revision_id, author)
            delete.append(_text_run(token, rpr_src, deleted=True))
            p_el.append(delete)
        else:
            insert = _revision_el("w:ins", revision_id, author)
            insert.append(_text_run(token, rpr_src))
            p_el.append(insert)


def set_para_deleted_tracked(
    p_el,
    revision_id: int,
    author: str = "DocPilot-AI",
) -> None:
    """把段落正文标记为删除修订，不移除块本身。"""
    if para_has_drawing(p_el):
        raise ExecuteError("Track Changes 删除段落暂不支持包含图片/对象的段落")
    old_text = para_text(p_el)
    rpr_src = _first_run_pr(p_el)
    _clear_paragraph_content(p_el)
    delete = _revision_el("w:del", revision_id, author)
    delete.append(_text_run(old_text, rpr_src, deleted=True))
    p_el.append(delete)


def set_para_text_full_tracked(
    p_el,
    text: str,
    revision_id: int,
    author: str = "DocPilot-AI",
) -> None:
    """把整段旧文本标记为删除，并把新文本标记为插入。"""
    if para_has_drawing(p_el):
        raise ExecuteError("Track Changes 单元格文字修订暂不支持包含图片/对象的段落")
    old_text = para_text(p_el)
    if old_text == text:
        return
    rpr_src = _first_run_pr(p_el)
    _clear_paragraph_content(p_el)
    if old_text:
        delete = _revision_el("w:del", revision_id, author)
        delete.append(_text_run(old_text, rpr_src, deleted=True))
        p_el.append(delete)
    if text:
        insert = _revision_el("w:ins", revision_id, author)
        insert.append(_text_run(text, rpr_src))
        p_el.append(insert)


def para_has_drawing(p_el) -> bool:
    return (
        p_el.find(".//" + qn("w:drawing")) is not None
        or p_el.find(".//" + qn("w:pict")) is not None
        or p_el.find(".//" + qn("w:object")) is not None
    )


def para_text(p_el) -> str:
    return "".join(t.text or "" for t in p_el.iter(qn("w:t")))


def set_para_text_keep_format(p_el, text: str) -> None:
    """保留段落属性与首 run 格式，只替换文字。"""
    runs = p_el.findall(qn("w:r"))
    if not runs:
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = text
        r.append(t)
        p_el.append(r)
        return
    first = runs[0]
    for extra in runs[1:]:
        extra.getparent().remove(extra)
    for t in first.findall(qn("w:t")):
        first.remove(t)
    for br in first.findall(qn("w:br")):
        first.remove(br)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    first.append(t)


def _first_run_pr(p_el):
    first_run = p_el.find(qn("w:r"))
    if first_run is None:
        return None
    rpr = first_run.find(qn("w:rPr"))
    return _copy.deepcopy(rpr) if rpr is not None else None


def _clear_paragraph_content(p_el) -> None:
    for child in list(p_el):
        if child.tag != qn("w:pPr"):
            p_el.remove(child)


def _diff_tokens(old_text: str, new_text: str) -> list[tuple[str, str]]:
    old_tokens = _tokenize(old_text)
    new_tokens = _tokenize(new_text)
    matcher = difflib.SequenceMatcher(a=old_tokens, b=new_tokens, autojunk=False)
    chunks: list[tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("equal", "delete", "replace"):
            chunks.append(("equal" if tag == "equal" else "delete", "".join(old_tokens[i1:i2])))
        if tag in ("insert", "replace"):
            chunks.append(("insert", "".join(new_tokens[j1:j2])))
    return chunks


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\s+|\w+|[^\w\s]+", text, flags=re.UNICODE)


def _revision_el(tag: str, revision_id: int, author: str):
    el = OxmlElement(tag)
    el.set(qn("w:id"), str(revision_id))
    el.set(qn("w:author"), author)
    el.set(qn("w:date"), _revision_date())
    return el


def _revision_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text_run(text: str, rpr_src=None, deleted: bool = False):
    r = OxmlElement("w:r")
    if rpr_src is not None:
        r.append(_copy.deepcopy(rpr_src))
    tag = "w:delText" if deleted else "w:t"
    t = OxmlElement(tag)
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def set_cell_text(tc, text: str) -> None:
    """_Cell：保留第一段格式写入文本，清掉多余段落。"""
    paras = tc.paragraphs
    set_para_text_keep_format(paras[0]._p, text)
    for p in paras[1:]:
        p._p.getparent().remove(p._p)


def set_cell_text_tracked(tc, text: str, revision_id: int) -> None:
    """_Cell：保留表格结构，用修订标记更新单元格文字。"""
    paras = tc.paragraphs
    set_para_text_full_tracked(paras[0]._p, text, revision_id)
    for p in paras[1:]:
        set_para_deleted_tracked(p._p, revision_id)


def clean_insert_table_title(title: str | None) -> str:
    if not title:
        return ""
    cleaned = re.sub(r"^\s*\d+(?:\.\d+)*[\.、\s-]*", "", title).strip()
    return cleaned or title.strip()


def build_table_el(doc, cells: List[List[str]], header: bool) -> Any:
    n_cols = max(len(r) for r in cells)
    table = doc.add_table(rows=len(cells), cols=n_cols)
    tbl_el = table._tbl
    apply_table_style(doc, tbl_el)
    for r, row in enumerate(cells):
        for c in range(n_cols):
            text = row[c] if c < len(row) else ""
            set_cell_text(table.cell(r, c), text)
            if header and r == 0:
                for p in table.cell(r, c).paragraphs:
                    for run in p.runs:
                        run.bold = True
    tbl_el.getparent().remove(tbl_el)
    return tbl_el


def apply_table_style(doc, tbl_el) -> None:
    tblpr = tbl_el.find(qn("w:tblPr"))
    style_id = _pick_table_style_id(doc)
    if style_id:
        st = OxmlElement("w:tblStyle")
        st.set(qn("w:val"), style_id)
        tblpr.insert(0, st)
        return
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement(f"w:{edge}")
        border.set(qn("w:val"), "single")
        border.set(qn("w:sz"), "4")
        border.set(qn("w:color"), "auto")
        borders.append(border)
    tblpr.append(borders)


def _pick_table_style_id(doc) -> str | None:
    for tbl in doc.element.body.iter(qn("w:tbl")):
        node = tbl.find(qn("w:tblPr") + "/" + qn("w:tblStyle"))
        if node is not None and node.get(qn("w:val")):
            return node.get(qn("w:val"))
    return None
