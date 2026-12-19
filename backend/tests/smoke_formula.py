"""LaTeX -> OMML 公式插入冒烟测试。"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document

from app.models.plan import EditPlan, PlanRecord
from app.services import executor, planner
from app.services.execution.errors import ExecuteError
from app.services.store import store


def make_doc(path: Path) -> None:
    doc = Document()
    doc.add_heading("公式测试", level=1)
    doc.add_paragraph("目标段落。")
    doc.save(str(path))


def document_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read("word/document.xml").decode("utf-8")


def main() -> None:
    sess = store.create_session()
    try:
        entry = sess.add_file("公式测试.docx")
        make_doc(entry.root / "v1.docx")
        entry.add_version("初始导入")
        planner.get_parsed(sess, entry.file_id)

        plan = EditPlan.model_validate({
            "summary": "插入两个可编辑公式",
            "operations": [
                {
                    "op": "insert_formula",
                    "target": {"file_id": entry.file_id, "anchor": "blk_1", "position": "after"},
                    "latex": r"\frac{a}{b}",
                    "display": True,
                },
                {
                    "op": "insert_formula",
                    "target": {"file_id": entry.file_id, "anchor": "blk_0", "position": "after"},
                    "latex": "x^2+y^2=z^2",
                    "display": False,
                },
            ],
        })
        errors = planner.validate_plan(sess, plan)
        assert not errors, f"校验失败: {errors}"
        rec = PlanRecord(plan_id="p_formula", plan=plan)
        sess.add_plan(rec)
        result = executor.execute_plan(sess, rec)
        assert result.affected_files[0].new_version == 2

        xml = document_xml(entry.docx_path())
        assert "<m:oMathPara" in xml, "display=true 未生成 m:oMathPara"
        assert "<m:oMath" in xml, "未生成 m:oMath"
        assert "<m:f>" in xml and "<m:num>" in xml and "<m:den>" in xml, "分式 OMML 缺失"
        assert "<m:sSup>" in xml, "上标 OMML 缺失"

        bad_plan = EditPlan.model_validate({
            "summary": "插入不支持公式",
            "operations": [
                {
                    "op": "insert_formula",
                    "target": {"file_id": entry.file_id, "anchor": "blk_1", "position": "after"},
                    "latex": r"\sqrt{a}",
                    "display": True,
                },
            ],
        })
        bad_rec = PlanRecord(plan_id="p_formula_bad", plan=bad_plan)
        sess.add_plan(bad_rec)
        try:
            executor.execute_plan(sess, bad_rec)
        except ExecuteError as exc:
            assert "LaTeX 公式转换失败" in str(exc)
            assert r"\sqrt" in str(exc)
        else:
            raise AssertionError("不支持的 LaTeX 命令应执行失败")
        assert entry.current_version == 2, "转换失败不应生成新版本"
    finally:
        store.drop(sess.session_id)

    print("[OK] LaTeX 到 OMML 公式插入冒烟测试通过")


if __name__ == "__main__":
    main()
