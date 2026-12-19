"""计划执行后按操作快照撤回冒烟测试。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.models.plan import EditPlan, PlanRecord
from app.services.store import store


def make_doc(path: Path) -> None:
    doc = Document()
    doc.add_heading("逐操作撤回测试", level=1)
    doc.add_paragraph("第一段：原始词。")
    doc.add_paragraph("第二段：用于删除。")
    doc.save(str(path))


def doc_text(path: Path) -> str:
    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs)


def main() -> None:
    sess = store.create_session()
    client = TestClient(app)
    entry = sess.add_file("逐操作撤回.docx")
    make_doc(entry.root / "v1.docx")
    entry.add_version("初始导入")

    plan = EditPlan.model_validate({
        "summary": "三步计划：替换、插入、删除",
        "operations": [
            {"op": "replace_text", "file_id": entry.file_id,
             "find": "原始词", "replace": "已替换", "max_count": 1},
            {"op": "insert_paragraphs",
             "target": {"file_id": entry.file_id, "anchor": "blk_1", "position": "after"},
             "texts": ["插入段：应可撤回。"]},
            {"op": "delete_blocks",
             "source": {"file_id": entry.file_id, "start": "blk_2", "end": "blk_2"}},
        ],
    })
    rec = PlanRecord(plan_id="p_step_rollback", plan=plan)
    sess.add_plan(rec)

    resp = client.post(f"/api/sessions/{sess.session_id}/plans/{rec.plan_id}/confirm", json={})
    assert resp.status_code == 200, resp.text
    assert len(rec.checkpoints) == 3, "应记录每个操作前快照"
    text_v2 = doc_text(entry.docx_path())
    assert "已替换" in text_v2 and "插入段" in text_v2 and "用于删除" not in text_v2

    rollback_resp = client.post(
        f"/api/sessions/{sess.session_id}/plans/{rec.plan_id}/rollback-step",
        json={"before_op_index": 1},
    )
    assert rollback_resp.status_code == 200, rollback_resp.text
    text_v3 = doc_text(entry.docx_path())
    assert "已替换" in text_v3, "回到第2步前应保留第1步替换"
    assert "插入段" not in text_v3, "回到第2步前应撤回插入"
    assert "用于删除" in text_v3, "回到第2步前删除操作尚未发生"

    rollback_first = client.post(
        f"/api/sessions/{sess.session_id}/plans/{rec.plan_id}/rollback-step",
        json={"before_op_index": 0},
    )
    assert rollback_first.status_code == 200, rollback_first.text
    text_v4 = doc_text(entry.docx_path())
    assert "原始词" in text_v4, "回到第1步前应恢复原文"
    assert "已替换" not in text_v4 and "插入段" not in text_v4
    assert entry.current_version == 4, "每次撤回应生成新版本"

    store.drop(sess.session_id)
    print("[OK] 逐操作撤回冒烟测试通过")


if __name__ == "__main__":
    main()
