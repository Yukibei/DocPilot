"""脚注 OOXML G0 底座冒烟测试。"""
from __future__ import annotations

import sys
import tempfile
import zipfile
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document

from app.services.ooxml.footnotes import FootnoteInsert, add_footnotes

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_doc(path: Path) -> None:
    doc = Document()
    doc.add_heading("脚注底座测试", level=1)
    doc.add_paragraph("第一段正文，需要脚注。")
    doc.add_paragraph("第二段正文，也需要脚注。")
    doc.save(str(path))


def read_part(path: Path, name: str) -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read(name).decode("utf-8")


def part_names(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as zf:
        return set(zf.namelist())


def footnote_ids(xml_text: str) -> list[int]:
    root = etree.fromstring(xml_text.encode("utf-8"))
    ids: list[int] = []
    for node in root.iter(f"{{{W_NS}}}footnote"):
        raw = node.get(f"{{{W_NS}}}id")
        if raw and raw.lstrip("-").isdigit():
            ids.append(int(raw))
    return ids


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="docpilot_footnote_") as tmp:
        path = Path(tmp) / "footnote_infra.docx"
        make_doc(path)

        ids = add_footnotes(
            path,
            [
                FootnoteInsert(paragraph_index=1, text="第一条脚注内容。"),
                FootnoteInsert(paragraph_index=2, text="第二条脚注内容。"),
            ],
        )
        assert len(ids) == 2 and len(set(ids)) == 2, f"返回脚注 id 重复: {ids}"

        names = part_names(path)
        assert "word/footnotes.xml" in names, "DOCX 包缺少 word/footnotes.xml"

        document_xml = read_part(path, "word/document.xml")
        footnotes_xml = read_part(path, "word/footnotes.xml")
        content_types_xml = read_part(path, "[Content_Types].xml")
        rels_xml = read_part(path, "word/_rels/document.xml.rels")

        assert "<w:footnoteReference" in document_xml, "正文缺少 w:footnoteReference"
        assert "第一条脚注内容" in footnotes_xml, "footnotes.xml 缺少第一条脚注文本"
        assert "第二条脚注内容" in footnotes_xml, "footnotes.xml 缺少第二条脚注文本"
        assert "wordprocessingml.footnotes+xml" in content_types_xml, "缺少脚注 content type"
        assert "/relationships/footnotes" in rels_xml, "缺少脚注 relationship"

        all_ids = footnote_ids(footnotes_xml)
        positive_ids = [footnote_id for footnote_id in all_ids if footnote_id > 0]
        assert len(positive_ids) == len(set(positive_ids)), f"脚注 id 不唯一: {positive_ids}"
        assert set(ids).issubset(set(positive_ids)), "返回 id 未写入 footnotes.xml"

    print("[OK] 脚注 OOXML G0 底座冒烟测试通过")


if __name__ == "__main__":
    main()
