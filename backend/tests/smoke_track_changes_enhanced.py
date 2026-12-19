"""Track Changes 增强能力冒烟测试。"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.models.plan import EditPlan, PlanRecord
from app.services.store import store


def make_doc(path: Path) -> None:
    doc = Document()
    doc.add_heading("增强修订测试文档", level=1)
    doc.add_paragraph("这一段保留，用作锚点。")
    doc.add_paragraph("这一段需要被删除。")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "字段"
    table.cell(0, 1).text = "值"
    table.cell(1, 0).text = "状态"
    table.cell(1, 1).text = "旧值"
    doc.save(str(path))


def read_docx_part(path: Path, name: str) -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read(name).decode("utf-8")


def add_file_with_doc(sess, name: str):
    file_entry = sess.add_file(name)
    make_doc(file_entry.root / "v1.docx")
    file_entry.add_version("初始导入")
    return file_entry


def assert_failed_without_version(resp, file_entry, record) -> None:
    assert resp.status_code == 500, resp.text
    assert resp.json()["detail"]["code"] == 3001
    assert file_entry.current_version == 1, "失败操作不应生成新版本"
    assert record.status == "failed", "失败计划应标记为 failed"


def main() -> None:
    sess = store.create_session()
    client = TestClient(app)
    try:
        fa = add_file_with_doc(sess, "增强修订成功.docx")
        plan = EditPlan.model_validate({
            "summary": "以修订模式删除段落并更新表格单元格",
            "operations": [
                {
                    "op": "delete_blocks",
                    "source": {"file_id": fa.file_id, "start": "blk_2", "end": "blk_2"},
                },
                {
                    "op": "update_cells",
                    "file_id": fa.file_id,
                    "table": "blk_3",
                    "updates": [{"row": 1, "col": 1, "text": "新值"}],
                },
            ],
        })
        rec = PlanRecord(plan_id="p_track_enhanced", plan=plan)
        sess.add_plan(rec)

        resp = client.post(
            f"/api/sessions/{sess.session_id}/plans/p_track_enhanced/confirm",
            json={"execution_mode": "tracked"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["executed"] is True and data["execution_mode"] == "tracked", data
        assert fa.current_version == 2, "tracked 执行应生成新版本"

        document_xml = read_docx_part(fa.docx_path(), "word/document.xml")
        settings_xml = read_docx_part(fa.docx_path(), "word/settings.xml")
        assert "<w:trackRevisions" in settings_xml, "未开启 Word 修订设置"
        assert "<w:del" in document_xml, "delete_blocks 未生成 w:del"
        assert "<w:delText" in document_xml, "delete_blocks 未生成 w:delText"
        assert "这一段需要被删除" in document_xml, "被删除段落旧文本应保留"
        assert "<w:ins" in document_xml, "update_cells 未生成 w:ins"
        assert "旧值" in document_xml and "新值" in document_xml, "单元格新旧文本应同时保留"
        assert "<w:tbl" in document_xml, "update_cells 不应移除表格结构"

        fb = add_file_with_doc(sess, "增强修订表格删除失败.docx")
        table_delete_plan = EditPlan.model_validate({
            "summary": "尝试在修订模式删除表格块",
            "operations": [{
                "op": "delete_blocks",
                "source": {"file_id": fb.file_id, "start": "blk_3", "end": "blk_3"},
            }],
        })
        table_delete_rec = PlanRecord(plan_id="p_track_delete_table_bad", plan=table_delete_plan)
        sess.add_plan(table_delete_rec)
        table_delete_resp = client.post(
            f"/api/sessions/{sess.session_id}/plans/p_track_delete_table_bad/confirm",
            json={"execution_mode": "tracked"},
        )
        assert_failed_without_version(table_delete_resp, fb, table_delete_rec)

        fc = add_file_with_doc(sess, "增强修订结构操作失败.docx")
        unsupported_plan = EditPlan.model_validate({
            "summary": "尝试在修订模式插入表格",
            "operations": [{
                "op": "insert_table",
                "target": {"file_id": fc.file_id, "anchor": "blk_1", "position": "after"},
                "cells": [["字段", "值"], ["状态", "待确认"]],
                "header": True,
            }],
        })
        unsupported_rec = PlanRecord(plan_id="p_track_struct_bad", plan=unsupported_plan)
        sess.add_plan(unsupported_rec)
        unsupported_resp = client.post(
            f"/api/sessions/{sess.session_id}/plans/p_track_struct_bad/confirm",
            json={"execution_mode": "tracked"},
        )
        assert_failed_without_version(unsupported_resp, fc, unsupported_rec)
    finally:
        store.drop(sess.session_id)

    print("[OK] Track Changes 增强能力冒烟测试通过")


if __name__ == "__main__":
    main()
