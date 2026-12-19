"""知识文档分析结果的强类型组合契约。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.ingestion.cleaner import (
    CleanedParagraphBlock,
    CleanedSourceDocument,
    CleanedTableBlock,
    CleaningSummary,
)
from app.modules.knowledge.ingestion.models import ParsedSourceDocument, SourceParagraphBlock
from app.modules.knowledge.intake.classification import (
    DocumentClassification,
    DocumentKind,
    classify_document,
)
from app.modules.knowledge.intake.entity_extraction import DocumentEntity, extract_entities
from app.modules.knowledge.intake.quality import QualityIssue, QualityReport, build_quality_report


class DocumentAnalysisModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DocumentAnalysis(DocumentAnalysisModel):
    schema_version: Literal["1.0"] = "1.0"
    classification: DocumentClassification
    entities: tuple[DocumentEntity, ...] = Field(min_length=30)
    chapter_count: int = Field(ge=0)
    top_level_headings: tuple[str, ...] = ()
    cleaning: CleaningSummary
    quality: QualityReport


def _document_text(cleaned: CleanedSourceDocument) -> str:
    values: list[str] = []
    for block in cleaned.blocks:
        if isinstance(block, CleanedParagraphBlock):
            values.append(block.normalized_text)
        elif isinstance(block, CleanedTableBlock):
            values.extend(cell for row in block.normalized_rows for cell in row)
    return "\n".join(values)


def analyze_document(
    document: ParsedSourceDocument,
    cleaned: CleanedSourceDocument,
) -> DocumentAnalysis:
    """基于已经读取和清洗的结构生成可审计的入库分析结果。"""
    text = _document_text(cleaned)
    top_level_headings = tuple(
        block.text.strip()
        for block in document.blocks
        if isinstance(block, SourceParagraphBlock)
        and block.outline_level == 1
        and block.text.strip()
    )
    return DocumentAnalysis(
        classification=classify_document(document, text),
        entities=extract_entities(text),
        chapter_count=len({block.heading_path for block in cleaned.blocks}),
        top_level_headings=top_level_headings,
        cleaning=cleaned.summary,
        quality=build_quality_report(document, cleaned, text),
    )


__all__ = [
    "DocumentAnalysis",
    "DocumentClassification",
    "DocumentEntity",
    "DocumentKind",
    "QualityIssue",
    "QualityReport",
    "analyze_document",
]
