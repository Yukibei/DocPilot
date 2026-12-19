"""Word 脚注 OOXML 低层工具。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from app.services.ooxml.package import (
    PartUpdate,
    ensure_content_type_override,
    ensure_document_relationship,
    new_relationships_root,
    parse_xml_part,
    read_part,
    write_parts,
    xml_bytes,
)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
FOOTNOTES_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
)
FOOTNOTES_REL_TYPE = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes"
)

DOCUMENT_PART = "word/document.xml"
FOOTNOTES_PART = "word/footnotes.xml"
CONTENT_TYPES_PART = "[Content_Types].xml"
DOCUMENT_RELS_PART = "word/_rels/document.xml.rels"


class FootnoteError(ValueError):
    """脚注低层操作失败。"""


@dataclass(frozen=True)
class FootnoteInsert:
    paragraph_index: int
    text: str


@dataclass(frozen=True)
class FootnoteEntry:
    footnote_id: int
    text: str


def add_footnote(docx_path: str | Path, paragraph_index: int, text: str) -> int:
    """向正文第 N 个直接段落末尾插入脚注引用，并创建脚注正文。"""
    return add_footnotes(docx_path, [FootnoteInsert(paragraph_index, text)])[0]


def add_footnotes(docx_path: str | Path, inserts: Sequence[FootnoteInsert]) -> list[int]:
    """批量插入脚注，返回新建脚注 id。"""
    if not inserts:
        return []
    _validate_inserts(inserts)
    document_root = _required_xml(docx_path, DOCUMENT_PART)
    paragraphs = _body_paragraphs(document_root)
    next_id = next_footnote_id(docx_path, document_root)
    ids: list[int] = []
    entries: list[FootnoteEntry] = []
    for insert in inserts:
        if insert.paragraph_index >= len(paragraphs):
            raise FootnoteError(
                f"正文段落索引越界: {insert.paragraph_index}，共 {len(paragraphs)} 个"
            )
        footnote_id = next_id
        next_id += 1
        ids.append(footnote_id)
        entries.append(FootnoteEntry(footnote_id, insert.text))
        _append_reference_lxml(paragraphs[insert.paragraph_index], footnote_id)
    updates = [
        PartUpdate(DOCUMENT_PART, xml_bytes(document_root)),
        *_footnote_package_updates(docx_path, entries),
    ]
    write_parts(docx_path, updates)
    return ids


def next_footnote_id(docx_path: str | Path, document_root=None) -> int:
    """基于 footnotes.xml 与当前 document.xml 分配全文唯一脚注 id。"""
    root = document_root if document_root is not None else _required_xml(docx_path, DOCUMENT_PART)
    used = _existing_footnote_ids(_footnotes_root(docx_path))
    for node in root.iter(_w("footnoteReference")):
        _add_int_attr(used, node.get(_w("id")))
    candidate = 1
    while candidate in used:
        candidate += 1
    return candidate


def append_footnote_reference(paragraph, footnote_id: int) -> None:
    """向 python-docx 段落元素末尾追加 w:footnoteReference run。"""
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    style = OxmlElement("w:rStyle")
    style.set(qn("w:val"), "FootnoteReference")
    rpr.append(style)
    ref = OxmlElement("w:footnoteReference")
    ref.set(qn("w:id"), str(footnote_id))
    run.append(rpr)
    run.append(ref)
    paragraph.append(run)


def write_footnote_entries(docx_path: str | Path, entries: Sequence[FootnoteEntry]) -> None:
    """只更新 footnotes package 相关 parts，不改 document.xml。"""
    if entries:
        write_parts(docx_path, _footnote_package_updates(docx_path, entries))


def _validate_inserts(inserts: Sequence[FootnoteInsert]) -> None:
    for insert in inserts:
        if insert.paragraph_index < 0:
            raise FootnoteError(f"正文段落索引不能为负数: {insert.paragraph_index}")
        if not insert.text.strip():
            raise FootnoteError("脚注文本不能为空")


def _required_xml(docx_path: str | Path, part_name: str):
    data = read_part(docx_path, part_name)
    if data is None:
        raise FootnoteError(f"DOCX 缺少必要 part: {part_name}")
    return etree.fromstring(data)


def _body_paragraphs(document_root) -> list:
    body = document_root.find(_w("body"))
    if body is None:
        raise FootnoteError("document.xml 缺少 w:body")
    return [child for child in body if child.tag == _w("p")]


def _footnotes_root(docx_path: str | Path):
    return parse_xml_part(read_part(docx_path, FOOTNOTES_PART), _new_footnotes_root())


def _footnote_package_updates(
    docx_path: str | Path,
    entries: Sequence[FootnoteEntry],
) -> list[PartUpdate]:
    footnotes_root = _footnotes_root(docx_path)
    existing = _existing_footnote_ids(footnotes_root)
    for entry in entries:
        if entry.footnote_id not in existing:
            footnotes_root.append(_new_footnote(entry.footnote_id, entry.text))
            existing.add(entry.footnote_id)
    content_types_root = _required_xml(docx_path, CONTENT_TYPES_PART)
    rels_root = parse_xml_part(read_part(docx_path, DOCUMENT_RELS_PART), new_relationships_root())
    ensure_content_type_override(content_types_root, FOOTNOTES_PART, FOOTNOTES_CONTENT_TYPE)
    ensure_document_relationship(rels_root, FOOTNOTES_REL_TYPE, "footnotes.xml")
    return [
        PartUpdate(FOOTNOTES_PART, xml_bytes(footnotes_root)),
        PartUpdate(CONTENT_TYPES_PART, xml_bytes(content_types_root)),
        PartUpdate(DOCUMENT_RELS_PART, xml_bytes(rels_root)),
    ]


def _existing_footnote_ids(footnotes_root) -> set[int]:
    used: set[int] = set()
    for node in footnotes_root.iter(_w("footnote")):
        _add_int_attr(used, node.get(_w("id")))
    return used


def _add_int_attr(values: set[int], raw: str | None) -> None:
    if raw is None:
        return
    try:
        values.add(int(raw))
    except ValueError:
        return


def _append_reference_lxml(paragraph, footnote_id: int) -> None:
    run = etree.Element(_w("r"))
    rpr = etree.SubElement(run, _w("rPr"))
    style = etree.SubElement(rpr, _w("rStyle"))
    style.set(_w("val"), "FootnoteReference")
    ref = etree.SubElement(run, _w("footnoteReference"))
    ref.set(_w("id"), str(footnote_id))
    paragraph.append(run)


def _new_footnotes_root():
    root = etree.Element(_w("footnotes"), nsmap={"w": W_NS})
    root.append(_separator_footnote("-1", "separator"))
    root.append(_separator_footnote("0", "continuationSeparator"))
    return root


def _separator_footnote(footnote_id: str, kind: str):
    footnote = etree.Element(_w("footnote"))
    footnote.set(_w("type"), kind)
    footnote.set(_w("id"), footnote_id)
    p = etree.SubElement(footnote, _w("p"))
    r = etree.SubElement(p, _w("r"))
    etree.SubElement(r, _w(kind))
    return footnote


def _new_footnote(footnote_id: int, text: str):
    footnote = etree.Element(_w("footnote"))
    footnote.set(_w("id"), str(footnote_id))
    paragraph = etree.SubElement(footnote, _w("p"))
    ppr = etree.SubElement(paragraph, _w("pPr"))
    p_style = etree.SubElement(ppr, _w("pStyle"))
    p_style.set(_w("val"), "FootnoteText")

    ref_run = etree.SubElement(paragraph, _w("r"))
    ref_rpr = etree.SubElement(ref_run, _w("rPr"))
    ref_style = etree.SubElement(ref_rpr, _w("rStyle"))
    ref_style.set(_w("val"), "FootnoteReference")
    etree.SubElement(ref_run, _w("footnoteRef"))

    text_run = etree.SubElement(paragraph, _w("r"))
    text_node = etree.SubElement(text_run, _w("t"))
    text_node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    text_node.text = text
    return footnote


def _w(local_name: str) -> str:
    return f"{{{W_NS}}}{local_name}"
