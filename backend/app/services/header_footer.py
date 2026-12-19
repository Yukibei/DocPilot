"""页眉页脚块索引与文本编辑辅助。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterator, Literal

from docx.oxml.ns import qn

from app.models.document import ParagraphBlock
from app.services.execution.errors import ExecuteError

HFType = Literal["header", "footer", "first_page_header", "first_page_footer"]


@dataclass(frozen=True)
class HeaderFooterSpec:
    code: str
    attr: str
    hf_type: HFType
    part: str


@dataclass(frozen=True)
class HeaderFooterId:
    section: int
    code: str
    index: int


HF_SPECS: tuple[HeaderFooterSpec, ...] = (
    HeaderFooterSpec("hdr", "header", "header", "header"),
    HeaderFooterSpec("ftr", "footer", "footer", "footer"),
    HeaderFooterSpec("fhdr", "first_page_header", "first_page_header", "header"),
    HeaderFooterSpec("fftr", "first_page_footer", "first_page_footer", "footer"),
)

_HF_RE = re.compile(r"^s(?P<section>\d+)_(?P<code>hdr|ftr|fhdr|fftr)_(?P<index>\d+)$")
_SPEC_BY_CODE = {spec.code: spec for spec in HF_SPECS}


def is_header_footer_id(block_id: str | None) -> bool:
    return bool(_HF_RE.match(block_id or ""))


def parse_header_footer_id(block_id: str) -> HeaderFooterId:
    match = _HF_RE.match(block_id or "")
    if not match:
        raise ExecuteError(f"非法页眉页脚块 id: {block_id!r}")
    return HeaderFooterId(
        section=int(match.group("section")),
        code=match.group("code"),
        index=int(match.group("index")),
    )


def iter_header_footer_blocks(doc) -> list[ParagraphBlock]:
    blocks: list[ParagraphBlock] = []
    for section_idx, spec, index, paragraph in _iter_paragraphs(doc):
        try:
            style_name = paragraph.style.name or ""
        except Exception:
            style_name = ""
        blocks.append(
            ParagraphBlock(
                id=_block_id(section_idx, spec.code, index),
                style=style_name,
                level=None,
                text=paragraph.text.strip(),
                part="header_footer",
                section=section_idx,
                hf_type=spec.hf_type,
            )
        )
    return blocks


def iter_header_footer_paragraph_els(doc) -> Iterator[Any]:
    for _, _, _, paragraph in _iter_paragraphs(doc):
        yield paragraph._p


def find_header_footer_paragraph(doc, block_id: str) -> Any:
    ref = parse_header_footer_id(block_id)
    if ref.section >= len(doc.sections):
        raise ExecuteError(f"文档中不存在第 {ref.section} 节")
    spec = _SPEC_BY_CODE[ref.code]
    hf = getattr(doc.sections[ref.section], spec.attr)
    paragraphs = hf.paragraphs
    if ref.index >= len(paragraphs):
        raise ExecuteError(f"文档中不存在页眉页脚块 {block_id}")
    p_el = paragraphs[ref.index]._p
    if p_el.getparent() is None:
        raise ExecuteError(f"{block_id} 已被此前的操作删除，操作冲突")
    return p_el


def _iter_paragraphs(doc):
    for section_idx, section in enumerate(doc.sections):
        for spec in HF_SPECS:
            hf = getattr(section, spec.attr)
            if _skip_empty_linked_part(hf):
                continue
            for index, paragraph in enumerate(hf.paragraphs):
                yield section_idx, spec, index, paragraph


def _skip_empty_linked_part(hf) -> bool:
    if not getattr(hf, "is_linked_to_previous", False):
        return False
    return not any(_paragraph_has_content(p._p) for p in hf.paragraphs)


def _paragraph_has_content(p_el) -> bool:
    return bool(_para_text(p_el).strip()) or p_el.find(".//" + qn("w:drawing")) is not None


def _block_id(section: int, code: str, index: int) -> str:
    return f"s{section}_{code}_{index}"


def _para_text(p_el) -> str:
    return "".join(t.text or "" for t in p_el.iter(qn("w:t")))
