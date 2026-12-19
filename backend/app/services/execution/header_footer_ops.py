"""页眉页脚中的确定性文本操作。"""
from __future__ import annotations

from app.services import header_footer
from app.services.execution.errors import ExecuteError
from app.services.execution.primitives import (
    new_paragraph,
    new_tracked_paragraph,
    para_has_drawing,
    para_text,
    set_para_text_keep_format,
    set_para_text_tracked,
)


def replace_text(doc, find: str, replace: str, limit: int) -> int:
    count = 0
    for p_el in header_footer.iter_header_footer_paragraph_els(doc):
        if count >= limit:
            break
        full = para_text(p_el)
        if find not in full or para_has_drawing(p_el):
            continue
        take = min(full.count(find), limit - count)
        set_para_text_keep_format(p_el, full.replace(find, replace, take))
        count += take
    return count


def replace_text_tracked(doc, find: str, replace: str, limit: int, revision_id: int) -> int:
    count = 0
    next_id = revision_id
    for p_el in header_footer.iter_header_footer_paragraph_els(doc):
        if count >= limit:
            break
        full = para_text(p_el)
        if find not in full or para_has_drawing(p_el):
            continue
        take = min(full.count(find), limit - count)
        set_para_text_tracked(p_el, full.replace(find, replace, take), next_id)
        next_id += 1
        count += take
    return count


def insert_paragraphs(doc, anchor_id: str, position: str, texts: list[str], ppr_src=None) -> None:
    _insert_paragraphs(doc, anchor_id, position, texts, ppr_src, tracked=False)


def insert_paragraphs_tracked(
    doc,
    anchor_id: str,
    position: str,
    texts: list[str],
    ppr_src=None,
    revision_id: int = 1,
) -> None:
    _insert_paragraphs(
        doc, anchor_id, position, texts, ppr_src, tracked=True, revision_id=revision_id
    )


def _insert_paragraphs(
    doc,
    anchor_id: str,
    position: str,
    texts: list[str],
    ppr_src=None,
    tracked: bool = False,
    revision_id: int = 1,
) -> None:
    if position not in {"before", "after", "replace"}:
        raise ExecuteError(
            "页眉页脚插入只支持 target.position=before/after/replace，"
            f"当前为 {position}"
        )
    anchor = header_footer.find_header_footer_paragraph(doc, anchor_id)
    new_els = [
        new_tracked_paragraph(text, ppr_src, revision_id + i)
        if tracked else new_paragraph(text, ppr_src)
        for i, text in enumerate(texts)
    ]
    if position == "before":
        for el in new_els:
            anchor.addprevious(el)
    elif position == "after":
        ref = anchor
        for el in new_els:
            ref.addnext(el)
            ref = el
    else:
        for el in new_els:
            anchor.addprevious(el)
        anchor.getparent().remove(anchor)
