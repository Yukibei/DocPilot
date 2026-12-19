"""脚注、题注与引用底层接入冒烟测试。"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document

from app.models.plan import EditPlan, PlanRecord
from app.services import executor, planner
from app.services.ooxml import fields
from app.services.store import store

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_doc(path: Path) -> None:
    doc = Document()
    doc.add_heading("学术引用测试", level=1)
    doc.add_paragraph("这一段需要脚注。")
    doc.add_paragraph("图像占位段落。")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "数值"
    doc.save(str(path))


def read_docx_part(path: Path, name: str) -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read(name).decode("utf-8")


def bookmark_start_ids(document_xml: str) -> list[int]:
    root = etree.fromstring(document_xml.encode("utf-8"))
    ids: list[int] = []
    for node in root.iter(f"{{{W_NS}}}bookmarkStart"):
        raw = node.get(f"{{{W_NS}}}id")
        if raw and raw.isdigit():
            ids.append(int(raw))
    return ids


def main() -> None:
    ref_runs = fields.build_ref_field_runs("DocPilot_Figure_1")
    assert ref_runs[1][0].text == "REF DocPilot_Figure_1 \\h", "REF builder 未复用复杂域"

    sess = store.create_session()
    try:
        entry = sess.add_file("学术引用.docx")
        make_doc(entry.root / "v1.docx")
        entry.add_version("初始导入")

        plan = EditPlan.model_validate({
            "summary": "插入脚注和图表题注",
            "operations": [
                {
                    "op": "insert_footnote",
                    "target": {"file_id": entry.file_id, "anchor": "blk_1", "position": "after"},
                    "text": "这是脚注内容。",
                },
                {
                    "op": "insert_caption",
                    "target": {"file_id": entry.file_id, "anchor": "blk_2", "position": "after"},
                    "seq_name": "Figure",
                    "caption_text": "系统架构示意图",
                    "bookmarkable": True,
                },
                {
                    "op": "insert_caption",
                    "target": {"file_id": entry.file_id, "anchor": "blk_3", "position": "after"},
                    "seq_name": "Table",
                    "caption_text": "关键指标表",
                    "bookmarkable": True,
                },
            ],
        })
        errors = planner.validate_plan(sess, plan)
        assert not errors, f"校验失败: {errors}"

        rec = PlanRecord(plan_id="p_academic_refs", plan=plan)
        sess.add_plan(rec)
        result = executor.execute_plan(sess, rec)
        assert result.affected_files[0].new_version == 2

        out = entry.docx_path()
        document_xml = read_docx_part(out, "word/document.xml")
        footnotes_xml = read_docx_part(out, "word/footnotes.xml")
        settings_xml = read_docx_part(out, "word/settings.xml")

        assert "<w:footnoteReference" in document_xml, "正文缺少 w:footnoteReference"
        assert "这是脚注内容" in footnotes_xml, "footnotes.xml 缺少脚注文本"
        assert "SEQ Figure \\* ARABIC" in document_xml, "缺少 SEQ Figure 域代码"
        assert "SEQ Table \\* ARABIC" in document_xml, "缺少 SEQ Table 域代码"
        assert "系统架构示意图" in document_xml, "缺少图题注文本"
        assert "关键指标表" in document_xml, "缺少表题注文本"
        assert "w:updateFields" in settings_xml, "题注域未启用 updateFields"

        ids = bookmark_start_ids(document_xml)
        assert ids, "bookmarkable=true 未生成书签"
        assert len(ids) == len(set(ids)), f"bookmark id 不唯一: {ids}"
    finally:
        store.drop(sess.session_id)

    print("[OK] 脚注/题注/引用接入冒烟测试通过")


if __name__ == "__main__":
    main()
