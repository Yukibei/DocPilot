"""标准 DOCX 正文的只读结构解析。"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.document import Document as WordDocument
from docx.oxml.ns import qn
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.styles.style import BaseStyle
from docx.text.paragraph import Paragraph

from app.modules.knowledge.ingestion.models import (
    ParsedSourceDocument,
    SourceBlock,
    SourceMediaKind,
    SourceMediaReference,
    SourceParagraphBlock,
    SourceTableBlock,
)


W_SDT = qn("w:sdt")
W_SDT_CONTENT = qn("w:sdtContent")
W_P = qn("w:p")
W_TBL = qn("w:tbl")
W_TR = qn("w:tr")
W_TC = qn("w:tc")
W_PPR = qn("w:pPr")
W_OUTLINE_LEVEL = qn("w:outlineLvl")
W_VAL = qn("w:val")
R_EMBED = qn("r:embed")
R_ID = qn("r:id")
R_LINK = qn("r:link")

REQUIRED_PACKAGE_PARTS = frozenset({"[Content_Types].xml", "_rels/.rels", "word/document.xml"})
MEDIA_RELATIONSHIP_SUFFIXES = (
    "/image", "/oleObject", "/package", "/chart", "/diagramData",
)
HEADING_STYLE = re.compile(r"^(?:heading|标题)\s*([1-9])$", re.IGNORECASE)
TOC_MARKER = re.compile(r"(?:table of contents|\btoc\b|目录)", re.IGNORECASE)


class SourceReadError(ValueError):
    """源文档不是可读取的标准 DOCX。"""


@dataclass(frozen=True, slots=True)
class _BodyElement:
    element: CT_P | CT_Tbl
    is_navigation: bool


def read_standard_docx(path: Path) -> ParsedSourceDocument:
    """按正文顺序读取真实 OOXML DOCX，不修改源文件。"""
    source_path = path.resolve()
    _validate_ooxml_package(source_path)

    document = Document(str(source_path))
    blocks: list[SourceBlock] = []
    heading_stack: list[str] = []
    paragraph_index = 0
    table_index = 0
    media_reference_count = 0
    root_heading = source_path.stem

    for element_index, body_element in enumerate(_iter_body_elements(document.element.body)):
        element = body_element.element
        media_references = _read_media_references(document, element)
        media_reference_count += len(media_references)

        if isinstance(element, CT_P):
            paragraph = Paragraph(element, document)
            text = paragraph.text
            style = _paragraph_style(paragraph)
            style_name = style.name if style is not None and style.name is not None else ""
            is_navigation = body_element.is_navigation or _is_navigation_paragraph(
                element,
                style_name,
            )
            outline_level = None
            if not is_navigation:
                outline_level = _outline_level(element, style)

            if outline_level is not None and text.strip():
                heading_stack = heading_stack[: outline_level - 1]
                heading_stack.append(text.strip())

            blocks.append(
                SourceParagraphBlock(
                    element_index=element_index,
                    paragraph_index=paragraph_index,
                    text=text,
                    style_name=style_name,
                    outline_level=outline_level,
                    heading_path=tuple(heading_stack) or (root_heading,),
                    is_navigation=is_navigation,
                    media_references=media_references,
                )
            )
            paragraph_index += 1
            continue

        blocks.append(
            SourceTableBlock(
                element_index=element_index,
                table_index=table_index,
                rows=_read_table_rows(element, document),
                heading_path=tuple(heading_stack) or (root_heading,),
                is_navigation=body_element.is_navigation,
                has_nested_tables=_has_nested_tables(element),
                media_references=media_references,
            )
        )
        table_index += 1

    return ParsedSourceDocument(
        normalized_filename=source_path.name,
        normalized_source_sha256=_file_sha256(source_path),
        body_element_count=len(blocks),
        paragraph_count=paragraph_index,
        table_count=table_index,
        media_reference_count=media_reference_count,
        section_count=len(document.sections),
        blocks=tuple(blocks),
    )


def _validate_ooxml_package(path: Path) -> None:
    if not path.is_file():
        raise SourceReadError(f"找不到源文档：{path}")
    with path.open("rb") as source_file:
        if source_file.read(4)[:2] != b"PK":
            raise SourceReadError("文件不是 OOXML ZIP，必须先标准化")

    try:
        with ZipFile(path) as package:
            missing_parts = REQUIRED_PACKAGE_PARTS.difference(package.namelist())
    except BadZipFile as error:
        raise SourceReadError("文件不是有效的 OOXML ZIP") from error

    if missing_parts:
        missing_text = "、".join(sorted(missing_parts))
        raise SourceReadError(f"DOCX 缺少必需部件：{missing_text}")


def _iter_body_elements(
    container: BaseOxmlElement,
    inherited_navigation: bool = False,
) -> Iterator[_BodyElement]:
    for child in container.iterchildren():
        if isinstance(child, CT_P):
            yield _BodyElement(child, inherited_navigation)
        elif isinstance(child, CT_Tbl):
            yield _BodyElement(child, inherited_navigation)
        elif child.tag == W_SDT:
            content = child.find(W_SDT_CONTENT)
            if content is not None:
                is_navigation = inherited_navigation or _is_navigation_container(child)
                yield from _iter_body_elements(content, is_navigation)


def _is_navigation_container(element: BaseOxmlElement) -> bool:
    values: list[str] = []
    for tag_name in ("w:docPartGallery", "w:alias", "w:tag", "w:instrText"):
        for node in element.iter(qn(tag_name)):
            values.append(node.get(W_VAL) or node.text or "")
    return TOC_MARKER.search(" ".join(values)) is not None


def _is_navigation_paragraph(element: CT_P, style_name: str) -> bool:
    if TOC_MARKER.search(style_name):
        return True
    field_text = " ".join(node.text or "" for node in element.iter(qn("w:instrText")))
    return TOC_MARKER.search(field_text) is not None


def _paragraph_style(paragraph: Paragraph) -> BaseStyle | None:
    try:
        return paragraph.style
    except KeyError:
        return None


def _outline_level(element: CT_P, style: BaseStyle | None) -> int | None:
    paragraph_properties = element.find(W_PPR)
    if paragraph_properties is not None:
        outline = paragraph_properties.find(W_OUTLINE_LEVEL)
        if outline is not None:
            level = _parse_outline_value(outline.get(W_VAL))
            if level is not None:
                return level

    while style is not None:
        match = HEADING_STYLE.match((style.name or "").strip())
        if match:
            return int(match.group(1))
        style_properties = style.element.find(W_PPR)
        if style_properties is not None:
            outline = style_properties.find(W_OUTLINE_LEVEL)
            if outline is not None:
                level = _parse_outline_value(outline.get(W_VAL))
                if level is not None:
                    return level
        style = style.base_style
    return None


def _parse_outline_value(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        level = int(value) + 1
    except ValueError:
        return None
    return level if 1 <= level <= 9 else None


def _read_table_rows(element: CT_Tbl, document: WordDocument) -> tuple[tuple[str, ...], ...]:
    rows: list[tuple[str, ...]] = []
    for row in element.findall(W_TR):
        cells: list[str] = []
        for cell in row.findall(W_TC):
            paragraph_texts = [
                Paragraph(paragraph, document).text
                for paragraph in cell.findall(W_P)
            ]
            cells.append("\n".join(paragraph_texts))
        rows.append(tuple(cells))
    return tuple(rows)


def _has_nested_tables(element: CT_Tbl) -> bool:
    return any(cell.find(W_TBL) is not None for cell in element.iter(W_TC))


def _read_media_references(
    document: WordDocument,
    element: CT_P | CT_Tbl,
) -> tuple[SourceMediaReference, ...]:
    relationship_ids: set[str] = set()
    for node in element.iter():
        for attribute_name in (R_EMBED, R_ID, R_LINK):
            relationship_id = node.get(attribute_name)
            if relationship_id:
                relationship_ids.add(relationship_id)

    references: list[SourceMediaReference] = []
    for relationship_id in sorted(relationship_ids):
        relationship = document.part.rels.get(relationship_id)
        if relationship is None or not relationship.reltype.endswith(
            MEDIA_RELATIONSHIP_SUFFIXES
        ):
            continue

        media_kind = _media_kind(relationship.reltype, relationship.is_external)
        content_type = None
        if not relationship.is_external:
            content_type = relationship.target_part.content_type
        references.append(
            SourceMediaReference(
                relationship_id=relationship_id,
                relationship_type=relationship.reltype,
                target_name=relationship.target_ref,
                content_type=content_type,
                media_kind=media_kind,
                needs_ocr=media_kind is SourceMediaKind.IMAGE,
                needs_visual_parse=media_kind is not SourceMediaKind.IMAGE,
            )
        )
    return tuple(references)


def _media_kind(relationship_type: str, is_external: bool) -> SourceMediaKind:
    if is_external:
        return SourceMediaKind.EXTERNAL_MEDIA
    if relationship_type.endswith("/image"):
        return SourceMediaKind.IMAGE
    if relationship_type.endswith("/chart"):
        return SourceMediaKind.CHART
    return SourceMediaKind.EMBEDDED_OBJECT


def _file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as source_file:
        while data := source_file.read(8 * 1024 * 1024):
            digest.update(data)
    return digest.hexdigest()


__all__ = ["SourceReadError", "read_standard_docx"]
