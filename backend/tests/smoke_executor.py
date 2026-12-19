"""执行引擎冒烟测试（不依赖 LLM）：
真实样例 A(.doc 转来) + 现造 B.docx，验证跨文档复制表格/段落、替换、文本转表格、版本管理。
运行：项目根目录下 bash scripts/backend/smoke.sh
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document

from app.models.plan import EditPlan, PlanRecord
from app.services import converter, diff as diff_service, executor, planner
from app.services.store import store

SAMPLE = Path(__file__).resolve().parents[2] / Path("动车组零部件采购（技术部分）.doc")
CACHED = Path(__file__).parent / "_cache_sample.docx"


def make_target_docx(path: Path) -> None:
    doc = Document()
    doc.add_heading("采购评审报告", level=0)
    doc.add_heading("一、项目概述", level=1)
    doc.add_paragraph("本报告用于对动车组零部件采购（技术部分）进行评审汇总。")
    doc.add_heading("二、资质审查", level=1)
    doc.add_paragraph("资质审查结论如下，供应商产品清单见下。")
    doc.add_heading("三、评审结论", level=1)
    doc.add_paragraph("综合评审意见：待补充。")
    doc.save(str(path))


def main() -> None:
    sess = store.create_session()
    print("session:", sess.session_id)

    # 文件 A：真实样例（缓存转换结果，加快反复测试）
    if not CACHED.exists():
        converter.doc_to_docx(SAMPLE, CACHED)
    fa = sess.add_file(SAMPLE.name)
    shutil.copyfile(CACHED, fa.root / "v1.docx")
    fa.add_version("初始导入")

    # 文件 B：现造的目标文档
    fb = sess.add_file("采购评审报告.docx")
    make_target_docx(fb.root / "v1.docx")
    fb.add_version("初始导入")

    pa = planner.get_parsed(sess, fa.file_id)
    pb = planner.get_parsed(sess, fb.file_id)
    print(f"A blocks={pa['block_count']}, B blocks={pb['block_count']}")
    # B 结构：blk_0 标题0 / blk_1 一、 / blk_2 段 / blk_3 二、资质审查 / blk_4 段 / blk_5 三、 / blk_6 段

    plan = EditPlan.model_validate({
        "summary": "复制A的产品清单表到B资质审查节后；复制并整理若干段落；文本转表格演示；全文替换",
        "operations": [
            # 1) 跨文档复制表格（blk_69: 9行×3列 产品名称表）到 B 的 blk_4 之后
            {"op": "copy_blocks",
             "source": {"file_id": fa.file_id, "start": "blk_69", "end": "blk_69"},
             "target": {"file_id": fb.file_id, "anchor": "blk_4", "position": "after"}},
            # 2) 跨文档复制一段标题+正文（含样式迁移）到 B 文档末尾
            {"op": "copy_blocks",
             "source": {"file_id": fa.file_id, "start": "blk_36", "end": "blk_40"},
             "target": {"file_id": fb.file_id, "position": "doc_end"}},
            # 3) 文本转表格：把 B 的"评审结论"下一段转为表格
            {"op": "text_to_table",
             "source": {"file_id": fb.file_id, "start": "blk_6", "end": "blk_6"},
             "cells": [["评审项", "结论"], ["技术方案", "通过"], ["供应商资质", "合格"]],
             "header": True},
            # 4) 替换（注意：不能替换已被操作#3 转成表格的文本）
            {"op": "replace_text",
             "file_id": fb.file_id, "find": "评审汇总", "replace": "综合技术评审", "max_count": 0},
            # 5) 插入段落（模仿正文样式）
            {"op": "insert_paragraphs",
             "target": {"file_id": fb.file_id, "anchor": "blk_2", "position": "after"},
             "texts": ["本次评审依据招标文件技术规格书及相关国家标准执行。"],
             "style_like": "blk_2"},
            # 6) 格式预设：对开头几段应用商务文档基础字体/行距
            {"op": "apply_format_preset",
             "source": {"file_id": fb.file_id, "start": "blk_0", "end": "blk_2"},
             "preset": "business"},
        ],
    })

    errors = planner.validate_plan(sess, plan)
    assert not errors, f"校验失败: {errors}"
    print("plan 校验通过")

    rec = PlanRecord(plan_id="p_test", plan=plan)
    sess.add_plan(rec)
    result = executor.execute_plan(sess, rec)
    print("执行结果:", result)

    # 验证产物
    out = fb.docx_path()
    doc = Document(str(out))
    from app.services.parser import iter_body_blocks, parse_document
    parsed_after = parse_document(str(out), fb.file_id, fb.name)
    tbls = [b for b in parsed_after["blocks"] if b["kind"] == "tbl"]
    print(f"B v{fb.current_version}: blocks={parsed_after['block_count']}, tables={len(tbls)}")
    for t in tbls:
        print("  表格", t["id"], f"{t['rows']}x{t['cols']}", "首行:", t["preview"][0] if t["preview"] else "")
    full_text = "\n".join(b.get("text", "") for b in parsed_after["blocks"])
    assert "综合技术评审" in full_text, "替换未生效"
    assert "评审依据招标文件" in full_text, "插入未生效"
    assert len(tbls) >= 2, "表格数量不对（应有复制的表+转换的表）"
    assert doc.paragraphs[0].runs[0].font.size.pt == 10.5, "格式预设字号未生效"
    assert doc.paragraphs[0].runs[0].font.name == "宋体", "格式预设字体未生效"

    # PDF 转换验证（同时证明 docx 结构合法，Word/soffice 能打开）
    converter.docx_to_pdf(out, fb.pdf_path())
    print("PDF OK:", fb.pdf_path().stat().st_size // 1024, "KB")

    # 版本回滚验证
    assert fb.current_version == 2 and fa.current_version == 1, "版本语义错误：源文件不应产生新版本"
    diff = diff_service.build_version_diff(fb, fb.file_id, 1, 2)
    assert diff["stats"]["added"] >= 1, "Diff 未识别新增表格/块"
    assert diff["stats"]["changed"] >= 1, "Diff 未识别修改段落"
    assert any(
        item.get("block_kind") == "tbl" and "产品名称" in item.get("text", "")
        for item in diff["items"]
        if item.get("kind") == "added"
    ), "Diff 未包含新增表格的单元格内容"
    print("\n[OK] 执行引擎冒烟测试全部通过")
    print("产物：", out)


if __name__ == "__main__":
    main()
