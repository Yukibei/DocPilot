"""三个招标 Word 产物的统一构建入口。"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

from app.modules.tenders.domain.models import ClauseCategory, ReviewStatus, RiskLevel
from app.modules.tenders.domain.status import TenderArtifactType
from app.modules.tenders.generation.commercial import PENDING, add_commercial_section
from app.modules.tenders.generation.models import (
    GeneratedDocument,
    GenerationClause,
    GenerationContext,
)
from app.modules.tenders.generation.renderer import render_chapter_pages
from app.modules.tenders.generation.styles import (
    add_body,
    add_cover,
    add_keyword_paragraph,
    create_document,
    save,
    set_running_header,
    shade_paragraph,
)
from app.modules.tenders.generation.technical import add_technical_section

MUST_FILENAME = "01_招标文件结构化解析报告.docx"
CHAPTER3_FILENAME = "02_第三章评标办法.docx"
BID_FILENAME = "03_投标文件编制稿.docx"

_RISK_LABELS = {
    RiskLevel.CRITICAL: "可能导致否决或材料无效",
    RiskLevel.HIGH: "投标阶段高风险",
    RiskLevel.MEDIUM: "影响评分或需要重点复核",
    RiskLevel.LOW: "主要为履约风险",
    RiskLevel.INFO: "提示信息，不宜直接认定为废标",
}
_REVIEW_LABELS = {
    ReviewStatus.PENDING: "待人工复核",
    ReviewStatus.CONFIRMED: "人工已确认",
    ReviewStatus.REJECTED: "人工判定不纳入风险结论",
    ReviewStatus.EDITED: "人工修订后确认",
}

_OVERVIEW_FIELDS = (
    ("项目名称", "project_name"), ("项目类型", "project_type"),
    ("工程地点", "location"), ("建设规模", "construction_scale"),
    ("结构类型", "structure_type"), ("钢结构工程量", "steel_quantity"),
    ("跨度/高度", "span_height"), ("工期要求", "duration"),
    ("质量目标", "quality"), ("资质要求", "qualification"),
)


def _add_project_overview(doc: Document, context: GenerationContext) -> None:
    doc.add_heading("一、项目结构化信息", level=1)
    table = doc.add_table(rows=0, cols=4)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for index in range(0, len(_OVERVIEW_FIELDS), 2):
        row = table.add_row().cells
        left_label, left_key = _OVERVIEW_FIELDS[index]
        right_label, right_key = _OVERVIEW_FIELDS[index + 1]
        row[0].text, row[1].text = left_label, getattr(context.facts, left_key)
        row[2].text, row[3].text = right_label, getattr(context.facts, right_key)
        for cell in (row[0], row[2]):
            shade_paragraph(cell.paragraphs[0], "EAF3FF")


def _add_clause_entry(doc: Document, clause: GenerationClause, number: int) -> None:
    doc.add_heading(f"条目 {number:02d}｜第 {clause.page_number} 页", level=2)
    add_keyword_paragraph(doc, clause.text)
    paragraph = doc.add_paragraph()
    paragraph.add_run(
        f"规则初判：{_RISK_LABELS[clause.risk_level]}。{clause.reason} "
        f"复核状态：{_REVIEW_LABELS[clause.review_status]}。"
    )
    shade_paragraph(paragraph)


def _add_clause_group(
    doc: Document, title: str, clauses: list[GenerationClause], start: int
) -> int:
    doc.add_heading(title, level=1)
    if not clauses:
        add_body(doc, "未识别到对应条目，请结合招标原文人工复核。")
        return start
    number = start
    for clause in clauses:
        _add_clause_entry(doc, clause, number)
        number += 1
    return number


def build_mandatory_document(context: GenerationContext, output_path: Path) -> None:
    doc = create_document("compact_reference_guide", "招标文件智能处理 | 人工复核稿")
    set_running_header(doc, context.facts.project_name, "招标文件结构化解析报告")
    add_cover(
        doc,
        "招标文件智能解析",
        "结构化解析报告",
        "项目事实、目录结构、评分项和废标风险的统一人工复核成果",
        [
            f"来源：{context.source_filename}",
            f"原文件：{context.page_count}页",
            f"候选语义条款：{len(context.clauses)}条",
        ],
    )
    doc.add_heading("报告说明", level=1)
    note = doc.add_paragraph()
    note.add_run(
        "本报告由招标文件文字层及 OCR 结果生成，所有字段均保留来源页码并经过人工复核门禁。"
        "“必须”并不当然等于废标，风险结论仍须结合原文和最终招标解释确认。"
    )
    shade_paragraph(note, "FFF2CC")
    _add_project_overview(doc, context)
    doc.add_heading("二、目录结构", level=1)
    for chapter in context.chapters:
        add_body(
            doc,
            f"第 {chapter.chapter_number} 章  {chapter.title}（第 {chapter.start_page}—{chapter.end_page} 页）",
        )
    scoring = [item for item in context.clauses if item.category is ClauseCategory.SCORING_CONDITION]
    score_ids = {item.clause_id for item in scoring}
    risks = [
        item for item in context.clauses
        if item.clause_id not in score_ids
        and item.risk_level in (RiskLevel.CRITICAL, RiskLevel.HIGH)
        and item.review_status is not ReviewStatus.REJECTED
    ]
    assigned = score_ids | {item.clause_id for item in risks}
    others = [item for item in context.clauses if item.clause_id not in assigned]
    number = _add_clause_group(doc, "三、评分项", scoring, 1)
    number = _add_clause_group(doc, "四、废标风险", risks, number)
    _add_clause_group(doc, "五、其他必须条款", others, number)
    save(doc, output_path)


def build_chapter_three_document(
    context: GenerationContext, source_pdf: Path, work_dir: Path, output_path: Path
) -> None:
    chapter = context.chapter_three
    if chapter is None:
        raise ValueError("第三章尚未确认，不能生成原页文档")
    images = render_chapter_pages(source_pdf, chapter, work_dir)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(0.2)
    section.left_margin = section.right_margin = Cm(0.25)
    normal = doc.styles["Normal"]
    normal.paragraph_format.space_before = normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1
    for index, image in enumerate(images):
        paragraph = doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(0)
        paragraph.add_run().add_picture(str(image), width=Cm(20.3))
        if index < len(images) - 1:
            doc.add_page_break()
    doc.core_properties.title = f"第三章 {chapter.title}"
    save(doc, output_path)


def build_bid_document(context: GenerationContext, output_path: Path) -> None:
    facts = context.facts
    chapter_nine = context.chapter_nine
    if chapter_nine is None:
        raise ValueError("第九章尚未确认，不能生成投标文件编制底稿")
    doc = create_document("narrative_proposal", "招标文件智能处理 | 投标文件编制底稿")
    set_running_header(doc, facts.project_name, "投标文件编制底稿")
    add_cover(
        doc,
        "施工投标文件",
        facts.project_name,
        "依据招标文件全文与已确认第九章结构生成的可编辑编制底稿",
        [
            f"交易编号：{facts.transaction_no}",
            f"招标人：{facts.tenderer}",
            f"最高投标限价：{facts.ceiling_price}",
            f"投标人：{PENDING}",
            "编制日期：【待填写】",
        ],
    )
    doc.add_heading("编制说明", level=1)
    add_body(
        doc,
        f"本稿依据招标文件全文及第九章（第{chapter_nine.start_page}—"
        f"{chapter_nine.end_page}页）结构重组。项目事实来自人工确认记录；投标人身份、报价、"
        "证照、业绩、人员、账户、签章及证明材料均保留为待填写项。提交前还须结合最新澄清、"
        "补充通知、工程量清单、施工图和现场调查复核。",
    )
    add_commercial_section(doc, facts)
    add_technical_section(doc, facts)
    save(doc, output_path)


def build_all_documents(
    context: GenerationContext, source_pdf: Path, output_dir: Path, work_dir: Path
) -> tuple[GeneratedDocument, ...]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {TenderArtifactType.MUST_CLAUSES_DOCX: output_dir / MUST_FILENAME}
    build_mandatory_document(context, paths[TenderArtifactType.MUST_CLAUSES_DOCX])
    if context.chapter_three is not None:
        paths[TenderArtifactType.CHAPTER_THREE_DOCX] = output_dir / CHAPTER3_FILENAME
        build_chapter_three_document(
            context, source_pdf, work_dir, paths[TenderArtifactType.CHAPTER_THREE_DOCX]
        )
    if context.chapter_nine is not None:
        paths[TenderArtifactType.BID_DRAFT_DOCX] = output_dir / BID_FILENAME
        build_bid_document(context, paths[TenderArtifactType.BID_DRAFT_DOCX])
    return tuple(
        GeneratedDocument(kind.value, path.name, str(path))
        for kind, path in paths.items()
    )


__all__ = [
    "BID_FILENAME", "CHAPTER3_FILENAME", "MUST_FILENAME",
    "build_all_documents", "build_bid_document", "build_chapter_three_document",
    "build_mandatory_document",
]
