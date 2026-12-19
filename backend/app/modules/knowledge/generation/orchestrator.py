"""生成编排：规划 → 检索 → 受约束编写 → 确定性核验。

LLM 客户端是同步的，检索是异步的，因此模型调用统一放进线程，
避免在事件循环里阻塞住数据库和向量库的并发查询。

逐章编写时会把已完成章节的要点回传给模型：技术要求规定单章节生成
必须与已有章节保持语义连贯，各章独立生成会导致术语和参数互相打架。
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.contracts import (
    Evidence,
    GeneratedSection,
    GenerationResult,
    ProgressEvent,
    RetrievalQuery,
)
from app.modules.knowledge.generation.planner import plan_document
from app.modules.knowledge.generation.verifier import verify_sections
from app.modules.knowledge.generation.writer import write_section
from app.modules.knowledge.intake.tender_contracts import TenderOutline
from app.modules.knowledge.retrieval.searcher import EvidenceSearcher


ProgressSink = Callable[[ProgressEvent], None]

SUMMARY_PARAGRAPHS = 2
SUMMARY_CHARS = 90
RETRIEVAL_START = 10
RETRIEVAL_SPAN = 65


def _dedupe(evidences: list[Evidence]) -> tuple[Evidence, ...]:
    """同一切片可能被多个查询词命中，保留首次出现顺序并去重。"""
    seen: dict[str, Evidence] = {}
    for evidence in evidences:
        if evidence.chunk_id not in seen:
            seen[evidence.chunk_id] = evidence
    return tuple(seen.values())


def _summarize(section: GeneratedSection) -> str:
    """压缩成一行要点，供后续章节对齐术语与数据，不回灌整章正文。"""
    points = [
        paragraph.text[:SUMMARY_CHARS]
        for paragraph in section.paragraphs[:SUMMARY_PARAGRAPHS]
        if not paragraph.is_unsupported
    ]
    return f"{section.heading}：{'；'.join(points)}" if points else f"{section.heading}：（暂无定稿内容）"


class SectionTask(BaseModel):
    """一个待生成章节：检索什么、要响应哪些招标要求。

    requirements 为（编号, 正文）序对，编号贯穿写作与核验，
    用于判定招标要求是否被逐条响应。
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    heading: str = Field(min_length=1)
    queries: tuple[str, ...] = Field(min_length=1)
    requirements: tuple[tuple[str, str], ...] = Field(default=())


async def _run_sections(
    tasks: tuple[SectionTask, ...],
    searcher: EvidenceSearcher,
    top_k: int,
    emit: Callable[[str, str, int], None],
    source_sha256s: tuple[str, ...] = (),
) -> tuple[list[GeneratedSection], list[Evidence]]:
    sections: list[GeneratedSection] = []
    collected: list[Evidence] = []
    context_notes: list[str] = []
    total = len(tasks)

    for index, task in enumerate(tasks):
        base = RETRIEVAL_START + round(RETRIEVAL_SPAN * index / total)
        step = round(RETRIEVAL_SPAN / total / 2)

        emit("retrieving", f"正在检索知识库：{'、'.join(task.queries)}", base)
        hits: list[Evidence] = []
        for query in task.queries:
            hits.extend(
                await searcher.search(
                    RetrievalQuery(
                        question=query,
                        top_k=top_k,
                        source_sha256s=source_sha256s,
                    )
                )
            )
        evidences = _dedupe(hits)
        emit("reading", f"章节「{task.heading}」命中证据 {len(evidences)} 条", base + step)

        emit("drafting", f"正在生成草稿：{task.heading}", base + step)
        paragraphs = await asyncio.to_thread(
            write_section,
            task.heading,
            evidences,
            tuple(context_notes),
            task.requirements,
        )
        section = GeneratedSection(heading=task.heading, paragraphs=paragraphs)
        sections.append(section)
        context_notes.append(_summarize(section))
        collected.extend(evidences)

    return sections, collected


def _assemble(
    title: str,
    sections: list[GeneratedSection],
    collected: list[Evidence],
    emit: Callable[[str, str, int], None],
    requirement_labels: tuple[str, ...] = (),
) -> GenerationResult:
    used_ids = {
        evidence_id
        for section in sections
        for paragraph in section.paragraphs
        for evidence_id in paragraph.evidence_ids
    }
    cited = tuple(
        evidence for evidence in _dedupe(collected) if evidence.chunk_id in used_ids
    )

    emit("verifying", "正在事实核验", RETRIEVAL_START + RETRIEVAL_SPAN + 5)
    report = verify_sections(tuple(sections), cited, requirement_labels)
    detail = (
        f"核验完成：引用覆盖率 {report.citation_coverage:.0%}，"
        f"无依据断言 {report.unsupported_claims} 处，"
        f"数字未溯源 {report.number_conflicts} 处，"
        f"待补充缺口 {report.unsupported_notices} 处"
    )
    if report.requirement_total:
        detail += (
            f"，招标要求覆盖 {report.requirement_answered}/{report.requirement_total}"
        )
    emit("verifying", detail, 90)
    return GenerationResult(
        title=title,
        sections=tuple(sections),
        evidences=cited,
        verification=report,
    )


async def generate_document(
    requirement: str,
    qdrant_url: str,
    top_k: int,
    logger: logging.Logger,
    on_progress: ProgressSink | None = None,
    source_sha256s: tuple[str, ...] = (),
) -> GenerationResult:
    def emit(stage: str, detail: str, percent: int) -> None:
        logger.info(detail)
        if on_progress is not None:
            on_progress(ProgressEvent(stage=stage, detail=detail, percent=percent))

    emit("understanding", "正在理解任务", 3)
    plan = await asyncio.to_thread(plan_document, requirement)
    emit(
        "understanding",
        f"任务规划完成：{plan.title}，共 {len(plan.sections)} 个章节",
        RETRIEVAL_START,
    )

    tasks = tuple(
        SectionTask(heading=item.heading, queries=item.queries) for item in plan.sections
    )
    searcher = EvidenceSearcher(qdrant_url)
    try:
        sections, collected = await _run_sections(
            tasks, searcher, top_k, emit, source_sha256s
        )
    finally:
        await searcher.aclose()

    return _assemble(plan.title, sections, collected, emit)


async def generate_from_tender(
    outline: TenderOutline,
    selected_headings: tuple[str, ...],
    qdrant_url: str,
    top_k: int,
    logger: logging.Logger,
    on_progress: ProgressSink | None = None,
    source_sha256s: tuple[str, ...] = (),
) -> GenerationResult:
    """按招标文件拆出的应答清单逐章生成，写作全过程受招标要求约束。

    source_sha256s 限定检索范围：知识库含多份文档时，必须能指定只用哪几份，
    否则招标文件与历史标书的证据会混用，把甲方要求写成我方承诺。
    """

    def emit(stage: str, detail: str, percent: int) -> None:
        logger.info(detail)
        if on_progress is not None:
            on_progress(ProgressEvent(stage=stage, detail=detail, percent=percent))

    chosen = [
        section
        for section in outline.sections
        if not selected_headings or section.heading in selected_headings
    ]
    if not chosen:
        raise ValueError("没有选中任何应答章节")

    emit(
        "understanding",
        f"按招标应答清单编制：{len(chosen)} 个章节，"
        f"覆盖 {sum(len(item.requirements) for item in chosen)} 条招标要求",
        RETRIEVAL_START,
    )

    # 要求编号必须全局唯一：若每章各自从 R1 开始，跨章节编号会碰撞，
    # 覆盖率统计将把不同章节的要求算成同一条。
    tasks: list[SectionTask] = []
    counter = 0
    for section in chosen:
        numbered: list[tuple[str, str]] = []
        for item in section.requirements:
            counter += 1
            numbered.append((f"R{counter}", item.text))
        tasks.append(
            SectionTask(
                heading=section.heading,
                queries=section.retrieval_queries or (section.heading,),
                requirements=tuple(numbered),
            )
        )
    plan_tasks = tuple(tasks)
    labels = tuple(label for task in plan_tasks for label, _ in task.requirements)

    searcher = EvidenceSearcher(qdrant_url)
    try:
        sections, collected = await _run_sections(
            plan_tasks, searcher, top_k, emit, source_sha256s
        )
    finally:
        await searcher.aclose()

    title = outline.profile.project_name or outline.source_filename
    return _assemble(f"{title}　技术标应答", sections, collected, emit, labels)
