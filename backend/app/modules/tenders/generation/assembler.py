"""把已复核数据库记录组装为不可变生成上下文。"""
from __future__ import annotations

from app.modules.tenders.domain.models import ClauseCategory, ReviewStatus, RiskLevel
from app.modules.tenders.generation.models import (
    GenerationChapter,
    GenerationClause,
    GenerationContext,
    ProjectFacts,
)
from app.modules.tenders.persistence.artifacts import GenerationSourceData
from app.modules.tenders.persistence.analysis_models import TenderChapter


class GenerationGateViolation(ValueError):
    def __init__(self, reasons: tuple[str, ...]) -> None:
        self.reasons = reasons
        super().__init__("；".join(reasons))


def assemble_generation_context(source: GenerationSourceData) -> GenerationContext:
    reasons: list[str] = []
    chapters_by_number: dict[int, TenderChapter] = {
        item.chapter_number: item for item in source.chapters
    }
    pending_high = tuple(
        item.clause_id
        for item in source.clauses
        if RiskLevel(item.risk_level) in (RiskLevel.CRITICAL, RiskLevel.HIGH)
        and ReviewStatus(item.review_status) is ReviewStatus.PENDING
    )
    if pending_high:
        reasons.append(f"仍有{len(pending_high)}条关键或高风险条款待复核")
    pending_scoring = tuple(
        item.clause_id
        for item in source.clauses
        if ClauseCategory(item.category) is ClauseCategory.SCORING_CONDITION
        and ReviewStatus(item.review_status) is ReviewStatus.PENDING
    )
    if pending_scoring:
        reasons.append(f"仍有{len(pending_scoring)}条评分项待复核")
    if not source.facts:
        reasons.append("尚无可用的项目事实")
    unconfirmed_facts = tuple(
        item.label for item in source.facts if not item.confirmed or not item.value
    )
    if unconfirmed_facts:
        reasons.append(
            "以下项目事实尚未确认：" + "、".join(unconfirmed_facts[:8])
            + ("等" if len(unconfirmed_facts) > 8 else "")
        )
    if source.project.page_count is None:
        reasons.append("项目页数尚未确定")
    if reasons:
        raise GenerationGateViolation(tuple(reasons))

    chapter_three = chapters_by_number.get(3)
    chapter_nine = chapters_by_number.get(9)
    values: dict[str, str] = {
        item.fact_key: item.value
        for item in source.facts
        if item.value is not None
    }
    return GenerationContext(
        source_filename=source.project.original_filename,
        page_count=source.project.page_count,
        chapters=tuple(
            GenerationChapter(
                chapter.chapter_number,
                chapter.title,
                chapter.start_page,
                chapter.end_page,
            )
            for chapter in source.chapters
        ),
        chapter_three=(GenerationChapter(
            chapter_three.chapter_number,
            chapter_three.title,
            chapter_three.start_page,
            chapter_three.end_page,
        ) if chapter_three is not None and chapter_three.confirmed else None),
        chapter_nine=(GenerationChapter(
            chapter_nine.chapter_number,
            chapter_nine.title,
            chapter_nine.start_page,
            chapter_nine.end_page,
        ) if chapter_nine is not None and chapter_nine.confirmed else None),
        clauses=tuple(
            GenerationClause(
                clause_id=item.clause_id,
                text=item.text,
                category=ClauseCategory(item.category),
                risk_level=RiskLevel(item.risk_level),
                reason=item.reason,
                page_number=item.page_number,
                review_status=ReviewStatus(item.review_status),
            )
            for item in source.clauses
        ),
        facts=ProjectFacts.from_values(values),
    )


__all__ = ["GenerationGateViolation", "assemble_generation_context"]
