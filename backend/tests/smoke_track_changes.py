"""Track Changes 修订模式冒烟测试。"""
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
    doc.add_heading("修订测试文档", level=1)
    doc.add_paragraph("交付周期为30天，质量要求保持不变。")
    doc.add_paragraph("本段用于测试不支持操作的回滚。")
    doc.save(str(path))


def read_docx_part(path: Path, name: str) -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read(name).decode("utf-8")


def main() -> None:
    sess = store.create_session()
    client = TestClient(app)

    fa = sess.add_file("修订模式.docx")
    make_doc(fa.root / "v1.docx")
    fa.add_version("初始导入")

    plan = EditPlan.model_validate({
        "summary": "以修订模式替换交付周期并插入说明",
        "operations": [
            {"op": "replace_text", "file_id": fa.file_id,
             "find": "30天", "replace": "45天", "max_count": 1},
            {"op": "insert_paragraphs",
             "target": {"file_id": fa.file_id, "anchor": "blk_1", "position": "after"},
             "texts": ["新增审阅段落：请项目经理确认交付周期。"],
             "style_like": "blk_1"},
        ],
    })
    rec = PlanRecord(plan_id="p_track", plan=plan)
    sess.add_plan(rec)

    resp = client.post(
        f"/api/sessions/{sess.session_id}/plans/p_track/confirm",
        json={"execution_mode": "tracked"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["executed"] is True and data["execution_mode"] == "tracked", data
    assert fa.current_version == 2, "tracked 执行应生成新版本"

    out = fa.docx_path()
    document_xml = read_docx_part(out, "word/document.xml")
    settings_xml = read_docx_part(out, "word/settings.xml")
    assert "<w:trackRevisions" in settings_xml, "未开启 Word 修订设置"
    assert "<w:ins" in document_xml, "未生成插入修订"
    assert "<w:del" in document_xml and "<w:delText" in document_xml, "未生成删除修订"
    assert "30天" in document_xml and "45天" in document_xml, "替换前后文本应同时保留"
    assert "新增审阅段落" in document_xml, "插入段落未写入修订内容"

    fb = sess.add_file("修订模式不支持操作.docx")
    make_doc(fb.root / "v1.docx")
    fb.add_version("初始导入")
    bad_plan = EditPlan.model_validate({
        "summary": "尝试在修订模式插入表格",
        "operations": [{
            "op": "insert_table",
            "target": {"file_id": fb.file_id, "anchor": "blk_2", "position": "after"},
            "cells": [["字段", "值"], ["状态", "待确认"]],
            "header": True,
        }],
    })
    bad_rec = PlanRecord(plan_id="p_track_bad", plan=bad_plan)
    sess.add_plan(bad_rec)
    bad_resp = client.post(
        f"/api/sessions/{sess.session_id}/plans/p_track_bad/confirm",
        json={"execution_mode": "tracked"},
    )
    assert bad_resp.status_code == 500, bad_resp.text
    assert bad_resp.json()["detail"]["code"] == 3001
    assert fb.current_version == 1, "不支持操作失败时不应生成新版本"
    assert bad_rec.status == "failed", "失败计划应标记为 failed"

    store.drop(sess.session_id)
    print("[OK] Track Changes 修订模式冒烟测试通过")


if __name__ == "__main__":
    main()
