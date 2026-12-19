"""招标 Word 文档的确定性 A4 样式与表格几何。"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from docx import Document
from docx.document import Document as DocumentType
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

CONTENT_WIDTH_DXA = 9180
BLUE = "1F4E79"
LIGHT_BLUE = "DCE6F1"
LIGHT_GRAY = "F2F4F7"
RED = "9C0006"
MUTED = "666666"


def set_run_font(run, size: float, bold: bool = False) -> None:
    run.font.name = "Calibri"
    run.font.size = Pt(size)
    run.bold = bold
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    for name, value in (("w:ascii", "Calibri"), ("w:hAnsi", "Calibri"), ("w:eastAsia", "宋体")):
        fonts.set(qn(name), value)


def _set_style_font(style, east_asia: str, size: float) -> None:
    style.font.name = "Calibri"
    style.font.size = Pt(size)
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:ascii"), "Calibri")
    fonts.set(qn("w:hAnsi"), "Calibri")
    fonts.set(qn("w:eastAsia"), east_asia)


def create_document(preset: str, footer_text: str) -> DocumentType:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin, section.bottom_margin = Cm(2.2), Cm(2.0)
    section.left_margin = section.right_margin = Cm(2.4)
    section.header_distance = section.footer_distance = Cm(1.25)
    normal = doc.styles["Normal"]
    _set_style_font(normal, "宋体", 10.5)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(8 if preset == "narrative_proposal" else 6)
    normal.paragraph_format.line_spacing = 1.33 if preset == "narrative_proposal" else 1.25
    for name, size, before, after, color in (
        ("Title", 24, 0, 12, "000000"),
        ("Subtitle", 12, 0, 18, MUTED),
        ("Heading 1", 16, 18, 10, BLUE),
        ("Heading 2", 13, 14, 7, BLUE),
        ("Heading 3", 11.5, 10, 5, "244062"),
    ):
        style = doc.styles[name]
        _set_style_font(style, "微软雅黑", size)
        style.font.bold = name != "Subtitle"
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run(footer_text)
    set_run_font(run, 9)
    run.font.color.rgb = RGBColor.from_string(MUTED)
    return doc


def set_running_header(doc: DocumentType, left: str, right: str) -> None:
    paragraph = doc.sections[0].header.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(f"{left}    |    {right}")
    set_run_font(run, 8.5)
    run.font.color.rgb = RGBColor.from_string(MUTED)


def add_cover(
    doc: DocumentType, kicker: str, title: str, subtitle: str, metadata: Iterable[str]
) -> None:
    doc.add_paragraph().paragraph_format.space_after = Pt(72)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(kicker)
    set_run_font(run, 11, True)
    run.font.color.rgb = RGBColor.from_string(BLUE)
    for style, text, size, bold in (
        ("Title", title, 24, True), ("Subtitle", subtitle, 12, False)
    ):
        paragraph = doc.add_paragraph(style=style)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(paragraph.add_run(text), size, bold)
    doc.add_paragraph().paragraph_format.space_after = Pt(42)
    for line in metadata:
        paragraph = doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(paragraph.add_run(line), 11)
    doc.add_page_break()


def add_body(doc: DocumentType, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    set_run_font(paragraph.add_run(text), 10.5)


def add_keyword_paragraph(doc: DocumentType, text: str, keyword: str = "必须") -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.keep_with_next = True
    parts = text.split(keyword)
    for index, part in enumerate(parts):
        if part:
            set_run_font(paragraph.add_run(part), 10.5)
        if index < len(parts) - 1:
            run = paragraph.add_run(keyword)
            set_run_font(run, 10.5, True)
            run.font.color.rgb = RGBColor.from_string(RED)


def shade_paragraph(paragraph, fill: str = LIGHT_GRAY) -> None:
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    paragraph._p.get_or_add_pPr().append(shading)


def _set_cell(cell, text: str, header: bool, font_size: float) -> None:
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.1
    set_run_font(paragraph.add_run(text), font_size, header)
    if header:
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), LIGHT_BLUE)
        cell._tc.get_or_add_tcPr().append(shading)


def _keep_row_together(row) -> None:
    properties = row._tr.get_or_add_trPr()
    if properties.find(qn("w:cantSplit")) is None:
        properties.append(OxmlElement("w:cantSplit"))


def add_table(
    doc: DocumentType,
    headers: list[str],
    rows: list[list[str]],
    widths_dxa: list[int],
    font_size: float = 9,
) -> None:
    if len(headers) != len(widths_dxa) or sum(widths_dxa) != CONTENT_WIDTH_DXA:
        raise ValueError("表格列数或总宽度无效")
    if any(len(row) != len(headers) for row in rows):
        raise ValueError("表格数据列数不一致")
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment, table.autofit = WD_TABLE_ALIGNMENT.LEFT, False
    for index, header in enumerate(headers):
        _set_cell(table.rows[0].cells[index], header, True, font_size)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    _keep_row_together(table.rows[0])
    for row in rows:
        added_row = table.add_row()
        _keep_row_together(added_row)
        cells = added_row.cells
        for index, value in enumerate(row):
            _set_cell(cells[index], value, False, font_size)
    _apply_geometry(table, widths_dxa)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _apply_geometry(table, widths_dxa: list[int]) -> None:
    properties = table._tbl.tblPr
    width = properties.first_child_found_in("w:tblW")
    if width is None:
        width = OxmlElement("w:tblW")
        properties.append(width)
    width.set(qn("w:type"), "dxa")
    width.set(qn("w:w"), str(CONTENT_WIDTH_DXA))
    indent = OxmlElement("w:tblInd")
    indent.set(qn("w:type"), "dxa")
    indent.set(qn("w:w"), "120")
    properties.append(indent)
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for value in widths_dxa:
        column = OxmlElement("w:gridCol")
        column.set(qn("w:w"), str(value))
        grid.append(column)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            cell_width = cell._tc.get_or_add_tcPr().get_or_add_tcW()
            cell_width.set(qn("w:type"), "dxa")
            cell_width.set(qn("w:w"), str(widths_dxa[index]))


def save(doc: DocumentType, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


__all__ = [
    "add_body", "add_cover", "add_keyword_paragraph", "add_table",
    "create_document", "save", "set_running_header", "shade_paragraph",
]
