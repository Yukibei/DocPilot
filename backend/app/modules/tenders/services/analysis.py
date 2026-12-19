"""组装不可变招标分析快照。"""
from __future__ import annotations

from typing import Sequence

from app.modules.tenders.domain.models import (
    AnalysisProvenance,
    PageText,
    TenderAnalysisSnapshot,
    TenderFacts,
)
from app.modules.tenders.services.chapter_detection import detect_chapters
from app.modules.tenders.services.clause_extraction import extract_mandatory_clauses
from app.modules.tenders.services.fact_extraction import extract_tender_facts

ANALYZER_VERSION = "1.0.0"
RULE_VERSION = "1.0.0"


def build_analysis_snapshot(
    *,
    source_sha256: str,
    pages: Sequence[PageText],
    facts: TenderFacts | None = None,
    model_version: str | None = None,
) -> TenderAnalysisSnapshot:
    """以确定性规则生成可持久化、可复现的分析快照。"""
    page_tuple = tuple(pages)
    return TenderAnalysisSnapshot(
        source_sha256=source_sha256,
        page_count=len(page_tuple),
        pages=page_tuple,
        chapters=detect_chapters(page_tuple),
        clauses=extract_mandatory_clauses(page_tuple),
        facts=facts or extract_tender_facts(page_tuple),
        provenance=AnalysisProvenance(
            analyzer_version=ANALYZER_VERSION,
            rule_version=RULE_VERSION,
            model_version=model_version,
        ),
    )


__all__ = ["ANALYZER_VERSION", "RULE_VERSION", "build_analysis_snapshot"]
