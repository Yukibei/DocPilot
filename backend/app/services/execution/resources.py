"""跨文档复制时的样式、编号和资源迁移。"""
from __future__ import annotations

import copy as _copy
import io
from typing import Any, Dict, List

from docx.oxml.ns import qn

RT_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
RT_NUMBERING = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering"

_R_ATTRS = [qn("r:embed"), qn("r:id"), qn("r:link"), qn("r:pict")]


def prepare_copied(src_doc, dst_doc, els: List[Any], warnings: List[str]) -> List[Any]:
    """deepcopy 源元素并完成跨文档资源迁移。"""
    copies = [_copy.deepcopy(el) for el in els]
    if src_doc is not dst_doc:
        _migrate_styles(src_doc, dst_doc, copies, warnings)
        _migrate_numbering(src_doc, dst_doc, copies, warnings)
        _migrate_relationships(src_doc, dst_doc, copies, warnings)
    return copies


def _collect_style_ids(el) -> set[str]:
    ids: set[str] = set()
    for tag in ("w:pStyle", "w:rStyle", "w:tblStyle"):
        for node in el.iter(qn(tag)):
            v = node.get(qn("w:val"))
            if v:
                ids.add(v)
    return ids


def _migrate_styles(src_doc, dst_doc, els: List[Any], warnings: List[str]) -> None:
    try:
        src_styles = src_doc.styles.element
        dst_styles = dst_doc.styles.element
        existing = {
            s.get(qn("w:styleId")) for s in dst_styles.findall(qn("w:style"))
        }
        want: set[str] = set()
        for el in els:
            want |= _collect_style_ids(el)

        def copy_style(sid: str) -> None:
            if not sid or sid in existing:
                return
            src = next(
                (
                    s
                    for s in src_styles.findall(qn("w:style"))
                    if s.get(qn("w:styleId")) == sid
                ),
                None,
            )
            if src is None:
                return
            dst_styles.append(_copy.deepcopy(src))
            existing.add(sid)
            for dep_tag in ("w:basedOn", "w:link", "w:next"):
                dep = src.find(qn(dep_tag))
                if dep is not None:
                    copy_style(dep.get(qn("w:val")))

        for sid in want:
            copy_style(sid)
    except Exception as exc:
        warnings.append(f"样式迁移部分失败: {exc}")


def _numbering_el(doc):
    try:
        part = doc.part.part_related_by(RT_NUMBERING)
        return part.element
    except (KeyError, ValueError):
        return None


def _migrate_numbering(src_doc, dst_doc, els: List[Any], warnings: List[str]) -> None:
    try:
        num_ids = set()
        for el in els:
            for node in el.iter(qn("w:numId")):
                v = node.get(qn("w:val"))
                if v and v != "0":
                    num_ids.add(v)
        if not num_ids:
            return
        src_numbering = _numbering_el(src_doc)
        dst_numbering = _numbering_el(dst_doc)
        if src_numbering is None or dst_numbering is None:
            if num_ids:
                warnings.append("目标或源文档缺少编号定义部件，列表编号可能丢失")
            return

        next_num = _max_val(dst_numbering, "w:num", "w:numId") + 1
        next_abs = _max_val(dst_numbering, "w:abstractNum", "w:abstractNumId") + 1
        mapping: Dict[str, str] = {}

        for nid in num_ids:
            src_num = next(
                (
                    n
                    for n in src_numbering.findall(qn("w:num"))
                    if n.get(qn("w:numId")) == nid
                ),
                None,
            )
            if src_num is None:
                continue
            abs_ref = src_num.find(qn("w:abstractNumId"))
            new_num = _copy.deepcopy(src_num)
            new_num.set(qn("w:numId"), str(next_num))
            if abs_ref is not None:
                next_abs = _copy_abstract_numbering(
                    src_numbering, dst_numbering, new_num, abs_ref, next_abs
                )
            dst_numbering.append(new_num)
            mapping[nid] = str(next_num)
            next_num += 1

        for el in els:
            for node in el.iter(qn("w:numId")):
                v = node.get(qn("w:val"))
                if v in mapping:
                    node.set(qn("w:val"), mapping[v])
    except Exception as exc:
        warnings.append(f"编号迁移部分失败: {exc}")


def _max_val(parent, tag: str, attr: str) -> int:
    vals = [int(n.get(qn(attr)) or 0) for n in parent.findall(qn(tag))]
    return max(vals, default=0)


def _copy_abstract_numbering(src_numbering, dst_numbering, new_num, abs_ref, next_abs: int) -> int:
    abs_id = abs_ref.get(qn("w:val"))
    src_abs = next(
        (
            a
            for a in src_numbering.findall(qn("w:abstractNum"))
            if a.get(qn("w:abstractNumId")) == abs_id
        ),
        None,
    )
    if src_abs is None:
        return next_abs
    new_abs = _copy.deepcopy(src_abs)
    new_abs.set(qn("w:abstractNumId"), str(next_abs))
    new_num.find(qn("w:abstractNumId")).set(qn("w:val"), str(next_abs))
    first_num = dst_numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(new_abs)
    else:
        dst_numbering.append(new_abs)
    return next_abs + 1


def _migrate_relationships(src_doc, dst_doc, els: List[Any], warnings: List[str]) -> None:
    src_rels = src_doc.part.rels
    for el in els:
        for node in el.iter():
            for attr in _R_ATTRS:
                rid = node.get(attr)
                if not rid:
                    continue
                rel = src_rels.get(rid)
                if rel is None:
                    continue
                try:
                    if rel.reltype == RT_IMAGE:
                        image_part, new_rid = dst_doc.part.get_or_add_image_part(
                            io.BytesIO(rel.target_part.blob)
                        )
                        node.set(attr, new_rid)
                    elif rel.is_external:
                        new_rid = dst_doc.part.relate_to(
                            rel.target_ref, rel.reltype, is_external=True
                        )
                        node.set(attr, new_rid)
                    else:
                        new_rid = dst_doc.part.relate_to(rel.target_part, rel.reltype)
                        node.set(attr, new_rid)
                except Exception as exc:
                    warnings.append(f"资源引用 {rid} 迁移失败({exc})，相关图片/链接可能丢失")

