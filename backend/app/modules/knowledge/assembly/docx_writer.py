"""把生成结果渲染成带引用的 DOCX。

核验报告一并写进文档：拦截稿会流转到人工手里，
问题清单必须跟着文件走，而不是只留在终端日志里。
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor

from app.modules.knowledge.contracts import Evidence, GenerationResult


EXCERPT_LIMIT = 300
WARNING_COLOR = RGBColor(0xC0, 0x00, 0x00)


def _build_numbering(evidences: tuple[Evidence, ...]) -> dict[str, str]:
    return {
        evidence.chunk_id: f"E{index}"
        for index, evidence in enumerate(evidences, start=1)
    }


def _write_body(document: Document, result: GenerationResult) -> None:
    numbering = _build_numbering(result.evidences)
    for section in result.sections:
        document.add_heading(section.heading, level=1)
        for paragraph in section.paragraphs:
            if paragraph.is_unsupported:
                block = document.add_paragraph()
                run = block.add_run(paragraph.text)
                run.bold = True
                run.font.color.rgb = WARNING_COLOR
                continue
            marks = "".join(
                f"[{numbering[chunk_id]}]"
                for chunk_id in paragraph.evidence_ids
                if chunk_id in numbering
            )
            document.add_paragraph(f"{paragraph.text}{marks}")


def _write_appendix(document: Document, result: GenerationResult) -> None:
    document.add_page_break()
    document.add_heading("引用证据附录", level=1)
    if not result.evidences:
        document.add_paragraph("本文档没有引用任何知识库证据。")
        return
    numbering = _build_numbering(result.evidences)
    for evidence in result.evidences:
        head = document.add_paragraph()
        label = head.add_run(f"{numbering[evidence.chunk_id]}　")
        label.bold = True
        head.add_run(
            f"{' > '.join(evidence.section_path)}　"
            f"定位：{evidence.locator}　"
            f"切片：{evidence.chunk_id[:12]}　"
            f"复用策略：{evidence.reuse_policy}"
        )
        excerpt = evidence.normalized_text[:EXCERPT_LIMIT]
        if len(evidence.normalized_text) > EXCERPT_LIMIT:
            excerpt = f"{excerpt}……"
        body = document.add_paragraph(f"原文：{excerpt}")
        body.paragraph_format.space_after = Pt(10)


VERDICT_TEXT = {
    "passed": "通过",
    "needs_supplement": "存在待补充缺口，本文件为待补稿，需人工补齐后方可交付",
    "blocked": "未通过，本文件为拦截稿",
}


def _write_verification(document: Document, result: GenerationResult) -> None:
    report = result.verification
    document.add_heading("核验报告", level=1)
    summary = document.add_paragraph()
    verdict = summary.add_run(VERDICT_TEXT.get(report.verdict, report.verdict))
    verdict.bold = True
    if report.verdict != "passed":
        verdict.font.color.rgb = WARNING_COLOR
    metrics = (
        f"引用覆盖率：{report.citation_coverage:.0%}　"
        f"无依据断言：{report.unsupported_claims} 处　"
        f"数字未溯源：{report.number_conflicts} 处　"
        f"待补充缺口：{report.unsupported_notices} 处"
    )
    if report.requirement_total:
        metrics += (
            f"　招标要求覆盖：{report.requirement_answered}/{report.requirement_total}"
            f"（{report.requirement_coverage:.0%}）"
        )
    document.add_paragraph(metrics)
    if not report.issues:
        document.add_paragraph("未发现需要人工处理的问题。")
        return
    document.add_paragraph("待人工处理的问题：")
    for issue in report.issues:
        document.add_paragraph(
            f"第 {issue.paragraph_index + 1} 段　[{issue.kind}]　{issue.detail}",
            style="List Bullet",
        )


def render_document(result: GenerationResult, output_path: Path) -> Path:
    """把生成结果渲染为 DOCX，返回实际写出的文件路径。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    document.add_heading(result.title, level=0)
    _write_body(document, result)
    _write_appendix(document, result)
    _write_verification(document, result)
    document.save(str(output_path))
    return output_path
