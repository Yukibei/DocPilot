"""目标位置锚点歧义治理冒烟测试。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document

from app.models.plan import EditPlan
from app.services import planner
from app.services.store import store


def make_duplicate_heading_docx(path: Path) -> None:
    doc = Document()
    doc.add_heading("项目技术规范", level=1)
    doc.add_heading("质量要求", level=2)
    doc.add_paragraph("第一处质量要求。")
    doc.add_heading("交付要求", level=2)
    doc.add_paragraph("中间内容。")
    doc.add_heading("质量要求", level=2)
    doc.add_paragraph("第二处质量要求。")
    doc.save(str(path))


def main() -> None:
    sess = store.create_session()
    target = sess.add_file("重复标题目标.docx")
    make_duplicate_heading_docx(target.root / "v1.docx")
    target.add_version("初始导入")

    ambiguous_plan = EditPlan.model_validate({
        "summary": "在质量要求后追加说明",
        "operations": [
            {
                "op": "insert_paragraphs",
                "target": {"file_id": target.file_id, "anchor": "blk_1", "position": "after"},
                "texts": ["新增质量说明。"],
            },
        ],
    })
    errors = planner.validate_plan(sess, ambiguous_plan)
    assert errors, "重复标题锚点应触发歧义错误"
    joined = "\n".join(errors)
    assert "目标锚点" in joined and "多个候选" in joined, joined
    assert "missing_info" in joined, joined

    clarification_plan = EditPlan.model_validate({
        "summary": "需要确认具体插入位置",
        "operations": [],
        "missing_info": [
            {
                "key": "target_anchor",
                "question": "文档中有多个“质量要求”，请确认插入到哪一处之后。",
                "kind": "choice",
                "options": ["第 1 处：blk_1", "第 2 处：blk_5"],
            },
        ],
    })
    assert not planner.validate_plan(sess, clarification_plan)
    print("[OK] 目标位置锚点歧义治理冒烟测试通过")


if __name__ == "__main__":
    main()
