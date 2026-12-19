from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.tasks.payloads import (
    TASK_PAYLOAD_ADAPTER,
    TenderGeneratePayload,
    serialize_payload,
)
from app.modules.tenders.domain.models import (
    ClauseCategory,
    ReviewStatus,
    RiskLevel,
)
from app.modules.tenders.generation.assembler import (
    GenerationGateViolation,
    assemble_generation_context,
)
from app.modules.tenders.persistence.analysis_models import (
    TenderChapter,
    TenderClause,
    TenderFactRecord,
)
from app.modules.tenders.persistence.artifacts import GenerationSourceData
from app.modules.tenders.persistence.project_models import TenderProject


def _source(
    *,
    chapters_confirmed: bool = True,
    clause_status: ReviewStatus = ReviewStatus.CONFIRMED,
    facts_confirmed: bool = True,
) -> GenerationSourceData:
    project_id = uuid4()
    project = TenderProject(
        id=project_id,
        organization_id=uuid4(),
        space_id=uuid4(),
        created_by_user_id=uuid4(),
        title="测试项目",
        original_filename="测试招标文件.pdf",
        content_type="application/pdf",
        source_storage_key="org/test/source.pdf",
        source_size_bytes=100,
        source_sha256="a" * 64,
        analysis_revision=2,
        page_count=20,
    )
    chapters = tuple(
        TenderChapter(
            id=uuid4(),
            project_id=project_id,
            chapter_number=number,
            title=title,
            kind=kind,
            start_page=start,
            end_page=end,
            confidence=0.99,
            evidence=["标题命中"],
            confirmed=chapters_confirmed,
        )
        for number, title, kind, start, end in (
            (3, "评标办法", "evaluation", 3, 8),
            (9, "投标文件格式", "bid_template", 15, 20),
        )
    )
    clauses = (
        TenderClause(
            id=uuid4(),
            project_id=project_id,
            clause_id="must_0123456789abcdef",
            text="投标人必须提交真实证明材料。",
            category=ClauseCategory.MATERIAL_REQUIRED,
            risk_level=RiskLevel.HIGH,
            reason="缺失可能影响响应性评审",
            confidence=0.95,
            page_number=4,
            start_offset=10,
            end_offset=24,
            keyword="必须",
            evidence_context="投标人必须提交真实证明材料。",
            review_status=clause_status,
        ),
    )
    values = {
        "project_name": "测试河道治理工程",
        "section_name": "第一标段",
        "tenderer": "某水利建设中心",
        "agent": "某咨询公司",
        "transaction_no": "TEST-001",
        "location": "某市",
        "scope": "以施工图纸和工程量清单为准",
        "ceiling_price": "人民币10,000,000.00元",
        "duration": "180日历天",
        "planned_start": "2026年9月1日",
        "planned_finish": "2027年2月27日",
        "quality": "合格",
        "validity": "90日历天",
        "guarantee": "人民币100,000.00元",
    }
    facts = tuple(
        TenderFactRecord(
            id=uuid4(),
            project_id=project_id,
            fact_key=key,
            label=key,
            value=value,
            confidence=0.99,
            confirmed=facts_confirmed,
        )
        for key, value in values.items()
    )
    return GenerationSourceData(project, chapters, clauses, facts)


def test_generation_payload_round_trip() -> None:
    payload = TenderGeneratePayload(project_id=uuid4(), analysis_revision=3)

    record = serialize_payload(payload)
    restored = TASK_PAYLOAD_ADAPTER.validate_python(record)

    assert isinstance(restored, TenderGeneratePayload)
    assert restored.analysis_revision == 3


def test_generation_gate_requires_confirmed_chapter_boundaries() -> None:
    with pytest.raises(GenerationGateViolation, match="第3章边界尚未人工确认"):
        assemble_generation_context(_source(chapters_confirmed=False))


def test_generation_gate_requires_high_risk_clause_review() -> None:
    with pytest.raises(GenerationGateViolation, match="高风险条款待复核"):
        assemble_generation_context(_source(clause_status=ReviewStatus.PENDING))


def test_generation_gate_requires_confirmed_project_facts() -> None:
    with pytest.raises(GenerationGateViolation, match="项目事实尚未确认"):
        assemble_generation_context(_source(facts_confirmed=False))


def test_generation_context_uses_only_confirmed_source_values() -> None:
    context = assemble_generation_context(_source())

    assert context.facts.project_name == "测试河道治理工程"
    assert context.chapter_three.start_page == 3
    assert context.chapter_nine.end_page == 20
    assert context.clauses[0].review_status is ReviewStatus.CONFIRMED
    assert "22.318" not in repr(context)
    assert "2400万元" not in repr(context)
