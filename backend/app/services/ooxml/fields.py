"""Word 复杂域代码 OOXML builder。

当前覆盖 TOC、PAGE、NUMPAGES；后续脚注/题注/引用可复用
`build_complex_field_runs()` 构造 REF、SEQ 等域代码。
"""
from __future__ import annotations

from typing import Any

from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def toc_instruction(levels: str = "1-3") -> str:
    return f'TOC \\o "{levels}" \\h \\z \\u'


def page_instruction() -> str:
    return "PAGE"


def numpages_instruction() -> str:
    return "NUMPAGES"


def seq_instruction(seq_name: str) -> str:
    return f"SEQ {seq_name} \\* ARABIC"


def ref_instruction(bookmark_name: str) -> str:
    return f"REF {bookmark_name} \\h"


def set_update_fields(doc: Any) -> None:
    """要求 Word/WPS/LibreOffice 打开文档时更新域。"""
    settings = doc.settings._element
    node = settings.find(qn("w:updateFields"))
    if node is None:
        node = OxmlElement("w:updateFields")
        settings.append(node)
    node.set(qn("w:val"), "true")


def build_toc_sdt(
    title: str = "目录",
    levels: str = "1-3",
    placeholder: str = "请在 Word 中更新目录",
) -> Any:
    sdt = OxmlElement("w:sdt")
    sdt.append(_toc_sdt_pr())
    content = OxmlElement("w:sdtContent")
    if title.strip():
        content.append(_text_paragraph(title.strip()))
    content.append(_field_paragraph(toc_instruction(levels), placeholder))
    sdt.append(content)
    return sdt


def build_page_field_runs(placeholder: str = "1") -> list[Any]:
    return build_complex_field_runs(page_instruction(), placeholder)


def build_numpages_field_runs(placeholder: str = "1") -> list[Any]:
    return build_complex_field_runs(numpages_instruction(), placeholder)


def build_seq_field_runs(seq_name: str, placeholder: str = "1") -> list[Any]:
    return build_complex_field_runs(seq_instruction(seq_name), placeholder)


def build_ref_field_runs(bookmark_name: str, placeholder: str = "1") -> list[Any]:
    return build_complex_field_runs(ref_instruction(bookmark_name), placeholder)


def build_complex_field_runs(instruction: str, placeholder: str = "") -> list[Any]:
    return [
        _field_char_run("begin"),
        _instruction_run(instruction),
        _field_char_run("separate"),
        _text_run(placeholder),
        _field_char_run("end"),
    ]


def _toc_sdt_pr() -> Any:
    sdt_pr = OxmlElement("w:sdtPr")
    doc_part_obj = OxmlElement("w:docPartObj")
    gallery = OxmlElement("w:docPartGallery")
    gallery.set(qn("w:val"), "Table of Contents")
    unique = OxmlElement("w:docPartUnique")
    doc_part_obj.append(gallery)
    doc_part_obj.append(unique)
    sdt_pr.append(doc_part_obj)
    return sdt_pr


def _field_paragraph(instruction: str, placeholder: str) -> Any:
    p = OxmlElement("w:p")
    for run in build_complex_field_runs(instruction, placeholder):
        p.append(run)
    return p


def _text_paragraph(text: str) -> Any:
    p = OxmlElement("w:p")
    p.append(_text_run(text))
    return p


def _field_char_run(kind: str) -> Any:
    run = OxmlElement("w:r")
    fld_char = OxmlElement("w:fldChar")
    fld_char.set(qn("w:fldCharType"), kind)
    run.append(fld_char)
    return run


def _instruction_run(instruction: str) -> Any:
    run = OxmlElement("w:r")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    run.append(instr)
    return run


def _text_run(text: str) -> Any:
    run = OxmlElement("w:r")
    node = OxmlElement("w:t")
    node.set(qn("xml:space"), "preserve")
    node.text = text
    run.append(node)
    return run
