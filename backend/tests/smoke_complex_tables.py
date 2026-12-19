"""复杂表格首切片冒烟测试：合并检测、嵌套表格标记、unmerge。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document
from docx.table import Table

from app.models.plan import EditPlan, PlanRecord
from app.services import executor, planner
from app.services.parser import parse_document_model
from app.services.store import store


def make_complex_table_docx(path: Path) -> None:
    doc = Document()
    doc.add_heading("复杂表格测试", level=1)
    table = doc.add_table(rows=3, cols=3)
    table.style = "Table Grid"

    table.cell(0, 0).text = "横向合并文本"
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 2).text = "普通单元格"

    table.cell(1, 0).text = "纵向合并文本"
    table.cell(1, 0).merge(table.cell(2, 0))
    table.cell(1, 1).text = "行1列1"
    table.cell(2, 1).text = "行2列1"

    nested_host = table.cell(1, 2)
    nested_host.text = "嵌套宿主"
    nested = nested_host.add_table(rows=1, cols=1)
    nested.cell(0, 0).text = "嵌套表格文本"
    table.cell(2, 2).text = "尾部单元格"

    doc.save(str(path))


def table_block(parsed) -> dict:
    tables = [block for block in parsed.model_dump()["blocks"] if block["kind"] == "tbl"]
    assert len(tables) == 1, f"应只解析到正文顶层表格，实际: {len(tables)}"
    return tables[0]


def all_table_text(path: Path) -> str:
    doc = Document(str(path))
    texts: list[str] = []

    def collect(table: Table) -> None:
        for row in table.rows:
            for cell in row.cells:
                texts.append(cell.text)
                for nested in cell.tables:
                    collect(nested)

    for table in doc.tables:
        collect(table)
    return "\n".join(texts)


def main() -> None:
    sess = store.create_session()
    entry = sess.add_file("复杂表格.docx")
    make_complex_table_docx(entry.root / "v1.docx")
    entry.add_version("初始导入")

    before = table_block(parse_document_model(str(entry.docx_path()), entry.file_id, entry.name))
    assert before["merged_regions"], "应检测到横向/纵向合并区域"
    assert before["has_nested_tables"] is True, "应标记嵌套表格"

    plan = EditPlan.model_validate({
        "summary": "拆开复杂表格中的合并单元格",
        "operations": [
            {"op": "unmerge_table", "file_id": entry.file_id, "table": before["id"]},
        ],
    })
    errors = planner.validate_plan(sess, plan)
    assert not errors, f"校验失败: {errors}"

    rec = PlanRecord(plan_id="p_complex_tables", plan=plan)
    sess.add_plan(rec)
    executor.execute_plan(sess, rec)

    after = table_block(parse_document_model(str(entry.docx_path()), entry.file_id, entry.name))
    assert len(after["merged_regions"]) < len(before["merged_regions"]), (
        before["merged_regions"],
        after["merged_regions"],
    )
    assert after["has_nested_tables"] is True, "unmerge 不应删除嵌套表格"

    text = all_table_text(entry.docx_path())
    assert "横向合并文本" in text, "横向合并 origin 文本不应丢失"
    assert "纵向合并文本" in text, "纵向合并 origin 文本不应丢失"
    assert "嵌套表格文本" in text, "嵌套表格文本不应丢失"

    store.drop(sess.session_id)
    print("[OK] 复杂表格合并检测与 unmerge 冒烟测试通过")


if __name__ == "__main__":
    main()
