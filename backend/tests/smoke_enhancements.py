"""#12 功能增强冒烟测试（不依赖 LLM）：
1. read_formats 模板格式提取（真实样例）
2. apply_format_preset + override 执行（模板分析→套用）
3. confirm selected_ops 逐条接受/拒绝（HTTP 层语义）
运行：backend 目录  PYTHONUTF8=1 .venv/Scripts/python tests/smoke_enhancements.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document
from docx.shared import Pt

from app.models.plan import EditPlan, PlanRecord
from app.services import parser, planner
from app.services.execution.runner import execute_plan
from app.services.store import store

CACHED = Path(__file__).parent / "_cache_sample.docx"


def make_doc(path: Path) -> None:
    doc = Document()
    doc.add_heading("测试文档", level=1)
    doc.add_paragraph("第一段：需要保留。")
    doc.add_paragraph("第二段：格式将被统一。")
    doc.add_paragraph("第三段：将被删除（若该操作被选中）。")
    doc.save(str(path))


def main() -> None:
    # ---- 1) read_formats：真实样例格式提取 ----
    assert CACHED.exists(), "缺少缓存样例，请先跑 smoke_executor.py"
    fmt_report = parser.read_formats(str(CACHED))
    print(fmt_report)
    assert "正文" in fmt_report and "字体" in fmt_report, "read_formats 输出缺关键字段"

    # ---- 2) apply_format_preset + override ----
    sess = store.create_session()
    fa = sess.add_file("增强测试.docx")
    make_doc(fa.root / "v1.docx")
    fa.add_version("初始导入")

    plan = EditPlan.model_validate({
        "summary": "按模板参数统一正文格式",
        "operations": [{
            "op": "apply_format_preset",
            "source": {"file_id": fa.file_id, "start": "blk_1", "end": "blk_2"},
            "preset": "office",
            "override": {"font": "仿宋_GB2312", "size_pt": 14, "line_spacing": 1.25},
        }],
    })
    assert not planner.validate_plan(sess, plan), "override 计划校验失败"
    rec = PlanRecord(plan_id="p_override", plan=plan)
    sess.add_plan(rec)
    execute_plan(sess, rec)

    doc = Document(str(fa.docx_path()))
    runs = doc.paragraphs[1].runs
    assert runs and runs[0].font.size == Pt(14), "override 字号未生效"
    assert runs[0].font.name == "仿宋_GB2312", "override 字体未生效"
    east = runs[0]._element.rPr.rFonts.get(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia"
    )
    assert east == "仿宋_GB2312", "中文 eastAsia 字体未写入"
    print(f"[OK] override 生效：v{fa.current_version} 字体=仿宋_GB2312 字号=14pt")

    # ---- 3) selected_ops 逐条执行（HTTP 层）----
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    fb = sess.add_file("逐条执行.docx")
    make_doc(fb.root / "v1.docx")
    fb.add_version("初始导入")

    plan2 = EditPlan.model_validate({
        "summary": "三项操作：替换、插入、删除",
        "operations": [
            {"op": "replace_text", "file_id": fb.file_id,
             "find": "需要保留", "replace": "已被替换", "max_count": 0},
            {"op": "insert_paragraphs",
             "target": {"file_id": fb.file_id, "position": "doc_end"},
             "texts": ["（新插入的结尾段）"]},
            {"op": "delete_blocks",
             "source": {"file_id": fb.file_id, "start": "blk_3", "end": "blk_3"}},
        ],
    })
    rec2 = PlanRecord(plan_id="p_partial", plan=plan2)
    sess.add_plan(rec2)

    # 越界/空选拦截
    r = client.post(f"/api/sessions/{sess.session_id}/plans/p_partial/confirm",
                    json={"answers": {}, "selected_ops": [0, 9]})
    assert r.status_code == 400, "越界下标应 400"
    r = client.post(f"/api/sessions/{sess.session_id}/plans/p_partial/confirm",
                    json={"answers": {}, "selected_ops": []})
    assert r.status_code == 400, "空选择应 400"

    # 只执行 #1 替换和 #2 插入，跳过 #3 删除
    r = client.post(f"/api/sessions/{sess.session_id}/plans/p_partial/confirm",
                    json={"answers": {}, "selected_ops": [0, 1]})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["executed"] and data["plan_id"] == "p_partial_sel", data
    assert rec2.status == "rejected", "原计划应关闭"
    assert sess.plans["p_partial_sel"].status == "executed", "子计划应已执行"

    texts = "\n".join(p.text for p in Document(str(fb.docx_path())).paragraphs)
    assert "已被替换" in texts, "选中的替换未生效"
    assert "新插入的结尾段" in texts, "选中的插入未生效"
    assert "将被删除" in texts, "未选中的删除不应执行"
    print(f"[OK] 逐条执行：2/3 项生效，跳过项未执行（v{fb.current_version}）")

    store.drop(sess.session_id)
    print("\n[OK] 功能增强冒烟测试全部通过（read_formats / override / selected_ops）")


if __name__ == "__main__":
    main()
