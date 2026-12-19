"""页眉页脚索引与编辑冒烟测试。"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document

from app.models.plan import EditPlan, PlanRecord
from app.services import executor, planner
from app.services.store import store


def make_doc(path: Path) -> None:
    doc = Document()
    section = doc.sections[0]
    section.different_first_page_header_footer = True
    section.header.paragraphs[0].text = "页眉旧文本"
    section.footer.paragraphs[0].text = "页脚原文"
    section.first_page_header.paragraphs[0].text = "首页眉文本"
    section.first_page_footer.paragraphs[0].text = "首页脚文本"
    doc.add_heading("正文标题", level=1)
    doc.add_paragraph("正文段落，用于确认 blk_ 寻址不受页眉页脚影响。")
    doc.save(str(path))


def read_parts(path: Path, prefix: str) -> str:
    chunks: list[str] = []
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if name.startswith(f"word/{prefix}") and name.endswith(".xml"):
                chunks.append(zf.read(name).decode("utf-8"))
    return "\n".join(chunks)


def main() -> None:
    sess = store.create_session()
    try:
        entry = sess.add_file("页眉页脚.docx")
        make_doc(entry.root / "v1.docx")
        entry.add_version("初始导入")

        parsed = planner.get_parsed(sess, entry.file_id)
        blocks = {block["id"]: block for block in parsed["blocks"]}
        assert parsed["block_count"] == 2, "正文块数量不应包含页眉页脚"
        assert blocks["blk_0"]["text"] == "正文标题", "正文 blk_0 寻址被破坏"
        assert blocks["s0_hdr_0"]["text"] == "页眉旧文本"
        assert blocks["s0_ftr_0"]["text"] == "页脚原文"
        assert blocks["s0_fhdr_0"]["hf_type"] == "first_page_header"
        assert blocks["s0_fftr_0"]["hf_type"] == "first_page_footer"
        assert blocks["s0_hdr_0"]["part"] == "header_footer"
        assert blocks["s0_hdr_0"]["section"] == 0

        plan = EditPlan.model_validate({
            "summary": "替换页眉文本并在页脚后插入说明",
            "operations": [
                {
                    "op": "replace_text",
                    "file_id": entry.file_id,
                    "find": "页眉旧文本",
                    "replace": "页眉新文本",
                    "max_count": 1,
                },
                {
                    "op": "insert_paragraphs",
                    "target": {
                        "file_id": entry.file_id,
                        "anchor": "s0_ftr_0",
                        "position": "after",
                    },
                    "texts": ["页脚新增段落"],
                    "style_like": "s0_ftr_0",
                },
            ],
        })
        errors = planner.validate_plan(sess, plan)
        assert not errors, f"校验失败: {errors}"
        rec = PlanRecord(plan_id="p_header_footer", plan=plan)
        sess.add_plan(rec)
        result = executor.execute_plan(sess, rec)
        assert result.affected_files[0].new_version == 2

        out = entry.docx_path()
        header_xml = read_parts(out, "header")
        footer_xml = read_parts(out, "footer")
        assert "页眉新文本" in header_xml and "页眉旧文本" not in header_xml
        assert "页脚原文" in footer_xml and "页脚新增段落" in footer_xml

        parsed_after = planner.get_parsed(sess, entry.file_id)
        after_blocks = {block["id"]: block for block in parsed_after["blocks"]}
        assert after_blocks["blk_0"]["text"] == "正文标题"
        assert after_blocks["s0_ftr_1"]["text"] == "页脚新增段落"
    finally:
        store.drop(sess.session_id)

    print("[OK] 页眉页脚索引与编辑冒烟测试通过")


if __name__ == "__main__":
    main()
