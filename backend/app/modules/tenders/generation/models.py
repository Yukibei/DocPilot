"""Word 生成阶段使用的强类型只读上下文。"""
from __future__ import annotations

from dataclasses import dataclass

from app.modules.tenders.domain.models import ClauseCategory, ReviewStatus, RiskLevel


@dataclass(frozen=True, slots=True)
class GenerationChapter:
    chapter_number: int
    title: str
    start_page: int
    end_page: int


@dataclass(frozen=True, slots=True)
class GenerationClause:
    clause_id: str
    text: str
    category: ClauseCategory
    risk_level: RiskLevel
    reason: str
    page_number: int
    review_status: ReviewStatus


@dataclass(frozen=True, slots=True)
class ProjectFacts:
    project_name: str
    project_type: str
    section_name: str
    tenderer: str
    agent: str
    transaction_no: str
    location: str
    construction_scale: str
    structure_type: str
    steel_quantity: str
    span_height: str
    qualification: str
    scope: str
    ceiling_price: str
    duration: str
    planned_start: str
    planned_finish: str
    quality: str
    validity: str
    guarantee: str

    @classmethod
    def from_values(cls, values: dict[str, str]) -> ProjectFacts:
        def value(key: str, label: str) -> str:
            return values.get(key) or f"【待填写：{label}】"

        return cls(
            project_name=value("project_name", "项目名称"),
            project_type=value("project_type", "项目类型"),
            section_name=value("section_name", "标段名称"),
            tenderer=value("tenderer", "招标人"),
            agent=value("agent", "招标代理机构"),
            transaction_no=value("transaction_no", "交易编号"),
            location=value("location", "建设地点"),
            construction_scale=value("construction_scale", "建设规模"),
            structure_type=value("structure_type", "结构类型"),
            steel_quantity=value("steel_quantity", "钢结构工程量"),
            span_height=value("span_height", "跨度/高度"),
            qualification=value("qualification", "资质要求"),
            scope=value("scope", "招标范围"),
            ceiling_price=value("ceiling_price", "最高投标限价"),
            duration=value("duration", "计划工期"),
            planned_start=value("planned_start", "计划开工日期"),
            planned_finish=value("planned_finish", "计划完工日期"),
            quality=value("quality", "质量要求"),
            validity=value("validity", "投标有效期"),
            guarantee=value("guarantee", "投标保证金"),
        )


@dataclass(frozen=True, slots=True)
class GenerationContext:
    source_filename: str
    page_count: int
    chapters: tuple[GenerationChapter, ...]
    chapter_three: GenerationChapter | None
    chapter_nine: GenerationChapter | None
    clauses: tuple[GenerationClause, ...]
    facts: ProjectFacts


@dataclass(frozen=True, slots=True)
class GeneratedDocument:
    artifact_type: str
    filename: str
    path: str


__all__ = [
    "GeneratedDocument",
    "GenerationChapter",
    "GenerationClause",
    "GenerationContext",
    "ProjectFacts",
]
