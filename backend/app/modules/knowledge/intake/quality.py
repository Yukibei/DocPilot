"""知识文档清洗结果的质量问题识别。"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.ingestion.cleaner import CleanedSourceDocument
from app.modules.knowledge.ingestion.models import ParsedSourceDocument, SourceParagraphBlock


class QualityIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(pattern=r"^[a-z][a-z0-9_]{1,99}$")
    severity: Literal["critical", "warning", "info"]
    message: str = Field(min_length=1)
    suggestion: str = Field(min_length=1)


class QualityReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["passed", "needs_review", "blocked"]
    issue_count: int = Field(ge=0)
    issues: tuple[QualityIssue, ...] = ()


def build_quality_report(
    document: ParsedSourceDocument,
    cleaned: CleanedSourceDocument,
    text: str,
) -> QualityReport:
    issues: list[QualityIssue] = []
    headings = [
        block.text.strip()
        for block in document.blocks
        if isinstance(block, SourceParagraphBlock)
        and block.outline_level == 1
        and block.text.strip()
    ]
    if not cleaned.blocks or not text.strip():
        issues.append(QualityIssue(
            code="empty_document", severity="critical",
            message="清洗后没有可入库的正文或表格内容",
            suggestion="补充可读取的正文内容，或确认源文件是否为扫描件。",
        ))
    if not headings:
        issues.append(QualityIssue(
            code="missing_headings", severity="warning",
            message="未识别到一级标题，章节索引可能不完整",
            suggestion="补充 Word 标题样式，或在入库前人工确认章节边界。",
        ))
    if cleaned.summary.dropped_blank_paragraph_count:
        issues.append(QualityIssue(
            code="blank_paragraphs_removed", severity="info",
            message=f"已清除 {cleaned.summary.dropped_blank_paragraph_count} 个空白段落",
            suggestion="无需处理；清洗记录已保留。",
        ))
    if any(block.media_references for block in document.blocks):
        issues.append(QualityIssue(
            code="media_requires_review", severity="warning",
            message="文档包含图片、图表或嵌入对象，媒体内容尚未完成 OCR/视觉解析",
            suggestion="核对媒体是否需要单独归档，并在后续 OCR/CAD 流程中补充。",
        ))
    if len(headings) != len(set(headings)):
        issues.append(QualityIssue(
            code="duplicate_headings", severity="warning",
            message="检测到重复的一级标题，章节定位可能发生歧义",
            suggestion="为重复章节补充编号或人工确认章节路径。",
        ))
    if re.search(r"(?:已废止|已作废|作废版本|旧版)", text):
        issues.append(QualityIssue(
            code="version_review_required", severity="warning",
            message="正文出现废止、作废或旧版提示，需确认版本状态",
            suggestion="补充规范编号和发布年份，并确认是否为现行版本。",
        ))
    status: Literal["passed", "needs_review", "blocked"] = "passed"
    if any(issue.severity == "critical" for issue in issues):
        status = "blocked"
    elif any(issue.severity == "warning" for issue in issues):
        status = "needs_review"
    return QualityReport(status=status, issue_count=len(issues), issues=tuple(issues))


__all__ = ["QualityIssue", "QualityReport", "build_quality_report"]
