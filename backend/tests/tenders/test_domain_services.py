from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.tenders.domain.models import (
    AnalysisProvenance,
    ChapterKind,
    ClauseCategory,
    PageText,
    RiskLevel,
    TenderAnalysisSnapshot,
)
from app.modules.tenders.services import (
    build_analysis_snapshot,
    detect_chapters,
    extract_mandatory_clauses,
    extract_tender_facts,
)
from app.modules.tenders.persistence import (
    TenderArtifact,
    TenderChapter,
    TenderClause,
    TenderFactRecord,
    TenderProject,
)


def _pages(*texts: str) -> tuple[PageText, ...]:
    return tuple(
        PageText(page_number=index, text=text)
        for index, text in enumerate(texts, start=1)
    )


def test_chapter_detection_ignores_table_of_contents_candidate() -> None:
    pages = _pages(
        "目录\n第三章 评标办法\n第四章 合同条款\n第九章 投标文件格式",
        "第一章 招标公告\n正文内容。",
        "第三章 评标办法\n评标委员会按照本章规定的方法评审。",
        "评审表和评分标准。",
        "第四章 合同条款及格式\n合同正文。",
        "第九章 投标文件格式\n投标函及投标函附录。",
    )

    chapters = detect_chapters(pages)
    evaluation = next(item for item in chapters if item.chapter_number == 3)
    template = next(item for item in chapters if item.chapter_number == 9)

    assert evaluation.kind is ChapterKind.EVALUATION
    assert evaluation.start_page == 3
    assert evaluation.end_page == 4
    assert template.kind is ChapterKind.BID_TEMPLATE
    assert template.start_page == 6
    assert template.end_page == 6
    assert evaluation.confidence > 0.8


def test_chapter_range_prefers_top_level_heading_over_later_subchapter() -> None:
    pages = _pages(
        "第三章 评标办法\n评审正文。",
        "评分表。",
        "第四章 合同条款及格式\n合同正文。",
        "第十章 工程安全\n合同内部编号，不是顶级第五章。",
        "第五章 图纸\n图纸目录。",
    )

    chapters = detect_chapters(pages)
    evaluation = next(item for item in chapters if item.chapter_number == 3)
    contract = next(item for item in chapters if item.chapter_number == 4)

    assert evaluation.end_page == 2
    assert contract.start_page == 3
    assert contract.end_page == 4


def test_clause_extraction_merges_same_sentence_and_preserves_evidence() -> None:
    pages = _pages(
        "投标人必须提供有效的资质证书，证书必须加盖单位公章，否则不予认定。"
        "承包人进场后必须服从监理人的现场管理。"
    )

    clauses = extract_mandatory_clauses(pages)

    assert len(clauses) == 2
    assert clauses[0].category is ClauseCategory.QUALIFICATION_HARD
    assert clauses[0].risk_level is RiskLevel.CRITICAL
    assert clauses[0].text.count("必须") == 2
    assert clauses[0].evidence.page_number == 1
    assert clauses[0].evidence.end_offset > clauses[0].evidence.start_offset
    assert clauses[1].category is ClauseCategory.PERFORMANCE_OBLIGATION
    assert clauses[1].risk_level is RiskLevel.LOW


def test_legal_term_is_not_marked_as_disqualification() -> None:
    clauses = extract_mandatory_clauses(
        _pages("本条适用于依法必须进行招标的项目，不构成独立响应要求。")
    )

    assert clauses[0].category is ClauseCategory.EXCEPTION_OR_TERMINOLOGY
    assert clauses[0].risk_level is RiskLevel.INFO


def test_multiple_sentences_in_same_numbered_item_are_merged() -> None:
    clauses = extract_mandatory_clauses(_pages(
        "1.2 响应要求\n投标人必须提交证书。证书必须加盖公章，否则无效。\n"
        "1.3 履约要求\n承包人必须服从现场管理。"
    ))

    assert len(clauses) == 2
    assert clauses[0].text.count("必须") == 2
    assert clauses[0].risk_level is RiskLevel.CRITICAL
    assert clauses[1].category is ClauseCategory.PERFORMANCE_OBLIGATION


def test_evaluation_formula_takes_precedence_over_construction_word() -> None:
    clauses = extract_mandatory_clauses(_pages(
        "评标基准价的下浮系数差值必须大于等于8%，工程施工项目按此计分。"
    ))

    assert clauses[0].category is ClauseCategory.SCORING_CONDITION
    assert clauses[0].risk_level is RiskLevel.MEDIUM


def test_fact_extraction_preserves_source_and_formats_values() -> None:
    pages = _pages(
        "河道治理工程（项目名称）\n河道治理工程一标段（标段名称）施工招标\n"
        "（招标投标交易编号：HNCS-2026-001）\n招标人：某水利中心\n"
        "招标代理机构：某咨询有限公司",
        "2.2 建设地点：甲镇、乙镇。\n2.3 项目基本情况：治理河道12千米。\n"
        "本项目招标控制价 48029583.47 元。\n工期要求：360天（日历日，下同），\n"
        "计划开工日期：2026-06-02，计划合同完（交）工日期：2027-05-28。",
        "投标有效期 90日历天\n投标保证金的金额：800000.00元人民币。",
    )

    facts = extract_tender_facts(pages)

    assert facts.value_or_placeholder("project_name", "项目名称") == "河道治理工程"
    assert facts.value_or_placeholder("tenderer", "招标人") == "某水利中心"
    assert facts.value_or_placeholder("agent", "招标代理机构") == "某咨询有限公司"
    assert facts.value_or_placeholder("ceiling_price", "最高投标限价") == "人民币48,029,583.47元"
    assert facts.value_or_placeholder("duration", "计划工期") == "360日历天"
    assert facts.value_or_placeholder("planned_finish", "计划完工日期") == "2027年5月28日"
    assert facts.value_or_placeholder("guarantee", "投标保证金") == "人民币800,000.00元"
    assert facts.get("ceiling_price").source_page == 2  # type: ignore[union-attr]


def test_missing_fact_never_inherits_example_value() -> None:
    facts = extract_tender_facts(_pages("仅有正文，没有项目封面字段。"))

    assert facts.get("project_name") is not None
    assert facts.get("project_name").value is None  # type: ignore[union-attr]
    assert facts.value_or_placeholder("project_name", "项目名称") == "【待填写：项目名称】"


def test_tender_persistence_tables_are_registered() -> None:
    assert TenderProject.__tablename__ == "tender_projects"
    assert TenderChapter.__tablename__ == "tender_chapters"
    assert TenderClause.__tablename__ == "tender_clauses"
    assert TenderFactRecord.__tablename__ == "tender_facts"
    assert TenderArtifact.__tablename__ == "tender_artifacts"


def test_snapshot_rejects_non_contiguous_pages() -> None:
    with pytest.raises(ValidationError, match="页面必须从 1 开始连续排列"):
        TenderAnalysisSnapshot(
            source_sha256="a" * 64,
            page_count=2,
            pages=(PageText(page_number=1, text="一"), PageText(page_number=3, text="三")),
            provenance=AnalysisProvenance(
                analyzer_version="1.0.0",
                rule_version="1.0.0",
            ),
        )


def test_snapshot_builder_keeps_rule_provenance() -> None:
    pages = _pages("第三章 评标办法\n投标人必须提供资质证书。")

    snapshot = build_analysis_snapshot(source_sha256="b" * 64, pages=pages)

    assert snapshot.page_count == 1
    assert snapshot.provenance.analyzer_version == "1.0.0"
    assert snapshot.provenance.rule_version == "1.0.0"
    assert snapshot.chapters[0].chapter_number == 3
    assert snapshot.clauses[0].evidence.page_number == 1
