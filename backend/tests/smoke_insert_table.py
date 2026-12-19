"""新表格插入目标文档的冒烟测试。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document

from app.models.plan import EditPlan, PlanRecord
from app.services import executor, planner
from app.services.store import store


def make_target_docx(path: Path) -> None:
    doc = Document()
    doc.add_heading("动车组零部件采购（技术部分）", level=1)
    doc.add_heading("C9 其他要求", level=2)
    doc.add_paragraph("目标文档结尾原有内容。")
    doc.save(str(path))


def main() -> None:
    sess = store.create_session()
    target = sess.add_file("动车组零部件采购（技术部分）.docx")
    make_target_docx(target.root / "v1.docx")
    target.add_version("初始导入")

    plan = EditPlan.model_validate({
        "summary": "将源文档小节内容整理为表格追加到目标文档末尾",
        "operations": [
            {
                "op": "insert_table",
                "target": {"file_id": target.file_id, "anchor": None, "position": "doc_end"},
                "title": "3.1.2 设计安全要求图表",
                "cells": [
                    ["序号", "设计理念主要方面", "要求说明"],
                    ["1", "安全标准保持", "不降低安全标准。"],
                    ["2", "冗余控制措施", "发生故障时提供冗余控制措施。"],
                ],
                "header": True,
            },
        ],
    })

    errors = planner.validate_plan(sess, plan)
    assert not errors, f"校验失败: {errors}"
    rec = PlanRecord(plan_id="p_insert_table", plan=plan)
    sess.add_plan(rec)
    executor.execute_plan(sess, rec)

    out = target.docx_path()
    doc = Document(str(out))
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    assert "目标文档结尾原有内容。" in paragraphs
    assert not any(text.startswith("3.1.2") for text in paragraphs)
    assert "设计安全要求图表" in paragraphs
    assert len(doc.tables) == 1
    assert doc.tables[0].cell(0, 0).text == "序号"
    assert doc.tables[0].cell(1, 1).text == "安全标准保持"
    print("[OK] 新表格插入目标文档冒烟测试通过")
    print("产物：", out)


if __name__ == "__main__":
    main()
