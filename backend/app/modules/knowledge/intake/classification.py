"""知识文档类型和标题的确定性识别。"""
from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.ingestion.models import ParsedSourceDocument, SourceParagraphBlock


class DocumentKind(StrEnum):
    STANDARD = "standard"
    HISTORICAL_TECHNICAL_BID = "historical_technical_bid"
    CONSTRUCTION_METHOD = "construction_method"
    HAZARDOUS_PROJECT = "hazardous_project"
    METHOD = "method"
    PATENT = "patent"
    PAPER = "paper"
    OTHER = "other"


class DocumentClassification(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: DocumentKind
    label: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=300)
    keywords: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    confidence: float = Field(ge=0, le=1)


_LABELS: dict[DocumentKind, str] = {
    DocumentKind.STANDARD: "规范标准",
    DocumentKind.HISTORICAL_TECHNICAL_BID: "历史技术标",
    DocumentKind.CONSTRUCTION_METHOD: "施工方案",
    DocumentKind.HAZARDOUS_PROJECT: "危大工程文件",
    DocumentKind.METHOD: "工法",
    DocumentKind.PATENT: "专利",
    DocumentKind.PAPER: "论文",
    DocumentKind.OTHER: "其他资料",
}

_KEYWORDS: dict[DocumentKind, tuple[str, ...]] = {
    DocumentKind.STANDARD: ("规范", "标准", "条文", "JGJ", "GB/T", "GB "),
    DocumentKind.HISTORICAL_TECHNICAL_BID: ("技术标", "投标文件", "投标书", "技术方案"),
    DocumentKind.CONSTRUCTION_METHOD: ("施工方案", "施工组织设计", "专项方案"),
    DocumentKind.HAZARDOUS_PROJECT: ("危大", "危险性较大", "专项施工方案"),
    DocumentKind.METHOD: ("工法", "工艺标准"),
    DocumentKind.PATENT: ("专利", "发明人", "权利要求"),
    DocumentKind.PAPER: ("摘要", "关键词", "参考文献", "论文"),
    DocumentKind.OTHER: (),
}


def classify_document(document: ParsedSourceDocument, text: str) -> DocumentClassification:
    haystack = f"{document.normalized_filename}\n{text[:12000]}".lower()
    scores = {
        kind: sum(haystack.count(keyword.lower()) for keyword in keywords)
        for kind, keywords in _KEYWORDS.items()
        if kind is not DocumentKind.OTHER
    }
    selected = max(scores, key=lambda kind: scores[kind], default=DocumentKind.OTHER)
    score = scores.get(selected, 0)
    if score == 0:
        selected = DocumentKind.OTHER
    matched = tuple(
        keyword for keyword in _KEYWORDS[selected]
        if keyword.lower() in haystack
    )
    title = next(
        (
            block.text.strip()
            for block in document.blocks
            if isinstance(block, SourceParagraphBlock)
            and block.outline_level == 1
            and block.text.strip()
        ),
        document.normalized_filename.rsplit(".", 1)[0],
    )
    confidence = 0.45 if selected is DocumentKind.OTHER else min(0.98, 0.58 + score * 0.06)
    return DocumentClassification(
        kind=selected,
        label=_LABELS[selected],
        title=title[:300],
        keywords=matched,
        reasons=(f"命中分类特征：{'、'.join(matched)}",) if matched else ("未命中明确分类特征",),
        confidence=confidence,
    )


__all__ = ["DocumentClassification", "DocumentKind", "classify_document"]
