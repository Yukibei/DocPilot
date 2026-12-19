"""图片资产插入 Word 的执行引擎冒烟测试。"""
from __future__ import annotations

import base64
import sys
import time
from pathlib import Path
from zipfile import ZipFile
import json

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.models.plan import EditPlan, PlanRecord
from app.services import executor, planner
from app.services.store import store

PNG_1X1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)


def make_target_docx(path: Path) -> None:
    doc = Document()
    doc.add_heading("图片插入测试", level=1)
    doc.add_paragraph("请把上传图片插入到这句话后面。")
    doc.save(str(path))


def assert_image_inserted(path: Path, caption: str | None = None) -> None:
    with ZipFile(path) as package:
        names = package.namelist()
    assert any(name.startswith("word/media/") and name.endswith(".png") for name in names)
    doc = Document(str(path))
    xml = doc._element.xml
    assert "wp:inline" in xml or "wp:anchor" in xml
    if caption:
        assert caption in "\n".join(p.text for p in doc.paragraphs)


def extract_plan_id(sse_text: str) -> str:
    for raw in sse_text.split("\n\n"):
        if not raw.startswith("event: plan"):
            continue
        data_line = next(line for line in raw.splitlines() if line.startswith("data: "))
        return json.loads(data_line.removeprefix("data: "))["plan_id"]
    raise AssertionError(f"未找到 plan 事件: {sse_text}")


def main() -> None:
    image_bytes = base64.b64decode(PNG_1X1)
    client = TestClient(app)
    created = client.post("/api/sessions")
    assert created.status_code == 200, created.text
    sid = created.json()["data"]["session_id"]
    uploaded = client.post(
        f"/api/sessions/{sid}/assets",
        files={"files": ("示例图片.png", image_bytes, "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    asset_id = uploaded.json()["data"][0]["asset_id"]
    sess = store.get(sid)
    assert sess is not None

    target = sess.add_file("目标文档.docx")
    make_target_docx(target.root / "v1.docx")
    target.add_version("初始导入")

    plan = EditPlan.model_validate({
        "summary": "把上传图片插入到目标文档指定段落后",
        "operations": [
            {
                "op": "insert_image",
                "target": {"file_id": target.file_id, "anchor": "blk_1", "position": "after"},
                "asset_id": asset_id,
                "width_cm": 4,
                "caption": "示例图片",
            },
        ],
    })
    errors = planner.validate_plan(sess, plan)
    assert not errors, f"校验失败: {errors}"

    rec = PlanRecord(plan_id="p_image", plan=plan)
    sess.add_plan(rec)
    result = executor.execute_plan(sess, rec)
    assert result.affected_files[0].file_id == target.file_id

    out = target.docx_path()
    assert_image_inserted(out, "示例图片")

    fast_created = client.post("/api/sessions")
    assert fast_created.status_code == 200, fast_created.text
    fast_sid = fast_created.json()["data"]["session_id"]
    fast_uploaded = client.post(
        f"/api/sessions/{fast_sid}/assets",
        files={"files": ("快路径图片.png", image_bytes, "image/png")},
    )
    assert fast_uploaded.status_code == 200, fast_uploaded.text
    fast_asset_id = fast_uploaded.json()["data"][0]["asset_id"]
    fast_sess = store.get(fast_sid)
    assert fast_sess is not None
    fast_target = fast_sess.add_file("快路径目标.docx")
    make_target_docx(fast_target.root / "v1.docx")
    fast_target.add_version("初始导入")

    chat_resp = client.post(
        f"/api/sessions/{fast_sid}/chat",
        json={
            "message": "把这张图片插入到文档末尾",
            "asset_ids": [fast_asset_id],
            "context_file_ids": [fast_target.file_id],
        },
    )
    assert chat_resp.status_code == 200, chat_resp.text
    assert "fast_plan" in chat_resp.text, "未命中图片插入快路径"
    fast_plan_id = extract_plan_id(chat_resp.text)
    confirm_resp = client.post(
        f"/api/sessions/{fast_sid}/plans/{fast_plan_id}/confirm",
        json={"answers": {}, "async_mode": True},
    )
    assert confirm_resp.status_code == 200, confirm_resp.text
    confirm_data = confirm_resp.json()["data"]
    assert confirm_data["queued"] is True
    job_id = confirm_data["job_id"]
    for _ in range(30):
        job_resp = client.get(f"/api/sessions/{fast_sid}/jobs/{job_id}")
        assert job_resp.status_code == 200, job_resp.text
        job = job_resp.json()["data"]
        if job["status"] == "succeeded":
            break
        time.sleep(0.1)
    else:
        raise AssertionError("异步图片插入任务未完成")
    assert_image_inserted(fast_target.docx_path())

    print("[OK] 图片插入 Word 冒烟测试通过")
    print("产物：", out)


if __name__ == "__main__":
    main()
