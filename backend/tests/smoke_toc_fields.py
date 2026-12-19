"""目录与 Word 域代码 builder 冒烟测试。"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document
from docx.oxml.ns import qn

from app.models.plan import EditPlan, PlanRecord
from app.services import executor, planner
from app.services.ooxml import fields
from app.services.store import store


def make_doc(path: Path) -> None:
    doc = Document()
    doc.add_heading("项目方案", level=1)
    doc.add_paragraph("正文内容。")
    doc.add_heading("实施计划", level=2)
    doc.add_paragraph("计划内容。")
    doc.save(str(path))


def read_docx_xml(path: Path, name: str) -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read(name).decode("utf-8")


def assert_field_builders() -> None:
    page_runs = fields.build_page_field_runs()
    numpages_runs = fields.build_numpages_field_runs()
    assert page_runs[0][0].get(qn("w:fldCharType")) == "begin"
    assert page_runs[1][0].text == "PAGE"
    assert numpages_runs[1][0].text == "NUMPAGES"
    assert numpages_runs[-1][0].get(qn("w:fldCharType")) == "end"


def main() -> None:
    assert_field_builders()
    sess = store.create_session()
    try:
        entry = sess.add_file("目录字段.docx")
        make_doc(entry.root / "v1.docx")
        entry.add_version("初始导入")

        plan = EditPlan.model_validate({
            "summary": "在文档开头插入目录",
            "operations": [
                {
                    "op": "insert_toc",
                    "target": {
                        "file_id": entry.file_id,
                        "anchor": None,
                        "position": "doc_start",
                    },
                    "title": "目录",
                    "levels": "1-3",
                },
            ],
        })
        errors = planner.validate_plan(sess, plan)
        assert not errors, f"校验失败: {errors}"

        rec = PlanRecord(plan_id="p_toc_fields", plan=plan)
        sess.add_plan(rec)
        executor.execute_plan(sess, rec)

        out = entry.docx_path()
        document_xml = read_docx_xml(out, "word/document.xml")
        settings_xml = read_docx_xml(out, "word/settings.xml")
        assert 'TOC \\o "1-3" \\h \\z \\u' in document_xml, "document.xml 未写入 TOC 域代码"
        assert "w:sdt" in document_xml and "目录" in document_xml, "目录 SDT 或标题缺失"
        assert "w:updateFields" in settings_xml, "settings.xml 未启用 updateFields"
        assert 'w:val="true"' in settings_xml, "updateFields 未设置为 true"
    finally:
        store.drop(sess.session_id)

    print("[OK] 目录字段与通用域代码 builder 冒烟测试通过")


if __name__ == "__main__":
    main()
