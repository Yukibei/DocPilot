"""执行编辑器 Agent 的知识库与招标文档工作流。"""
from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from app.config import BASE_DIR, settings
from app.modules.knowledge.assembly.docx_writer import render_document
from app.modules.knowledge.contracts import (
    QDRANT_URL,
    GenerationResult,
    ProgressEvent,
    RetrievalQuery,
)
from app.modules.knowledge.generation.orchestrator import generate_document, generate_from_tender
from app.modules.knowledge.intake.document_format import detect_format
from app.modules.knowledge.intake.pipeline import ingest_document
from app.modules.knowledge.intake.tender_contracts import TenderOutline
from app.modules.knowledge.intake.tender_parser import build_outline, extract_requirements
from app.modules.knowledge.logging_setup import configure_logger
from app.modules.knowledge.retrieval.searcher import EvidenceSearcher
from app.services.agent_workflows.models import WorkflowKind, WorkflowResult, WorkflowSource
from app.services.session.entities import FileEntry, Session


ProgressSink = Callable[[ProgressEvent], None]
_LOG_FILE = BASE_DIR.parent / "logs/knowledge/editor-agent.log"
_ALLOWED_TENDER_SUFFIXES = frozenset({".doc", ".docx", ".pdf"})


def execute_workflow(
    session: Session,
    kind: WorkflowKind,
    instruction: str,
    context_file_ids: list[str] | None,
    asset_ids: list[str],
    on_progress: ProgressSink,
) -> WorkflowResult:
    return asyncio.run(_execute(
        session, kind, instruction, context_file_ids, asset_ids, on_progress
    ))


async def _execute(
    session: Session,
    kind: WorkflowKind,
    instruction: str,
    context_file_ids: list[str] | None,
    asset_ids: list[str],
    on_progress: ProgressSink,
) -> WorkflowResult:
    logger = configure_logger("docpilot.editor_agent", _LOG_FILE)
    workspace = settings.workspace / "agent_workflows" / session.session_id / uuid.uuid4().hex
    workspace.mkdir(parents=True, exist_ok=True)

    if kind == WorkflowKind.KNOWLEDGE_INGEST:
        source = _selected_word(session, context_file_ids)
        ingest_source = _materialize_named_source(source, workspace)
        report = await ingest_document(ingest_source, workspace, logger, on_progress)
        return WorkflowResult(message=(
            f"《{source.name}》已加入知识库：导入 {report.chunk_count} 个切片，"
            f"完成 {report.tagged_count} 条标签记录，Qdrant 当前共 {report.collection_count} 个向量点。"
        ))
    if kind == WorkflowKind.KNOWLEDGE_SEARCH:
        return await _search_knowledge(instruction, on_progress)
    if kind == WorkflowKind.KNOWLEDGE_GENERATE:
        result = await generate_document(
            requirement=instruction, qdrant_url=QDRANT_URL, top_k=8,
            logger=logger, on_progress=on_progress,
        )
        entry = _save_result(session, result, "知识库生成文档.docx")
        return _generation_result(entry, result.verification.citation_coverage,
                                  result.verification.number_conflicts)

    source = _tender_source(session, context_file_ids, asset_ids)
    source_format = "PDF" if source.path.suffix.lower() == ".pdf" else detect_format(source.path).upper()
    detail = f"正在读取招标文件：{source.name}"
    if source_format == "DOC":
        detail = f"检测到旧版 Word 内容，正在转换并读取：{source.name}"
    on_progress(ProgressEvent(stage="reading", detail=detail, percent=8))
    candidates = await asyncio.to_thread(extract_requirements, source.path, workspace)
    on_progress(ProgressEvent(
        stage="understanding", detail=f"已识别 {len(candidates)} 条招标要求，正在归纳章节", percent=24
    ))
    outline = await asyncio.to_thread(build_outline, source.name, candidates, logger)
    if kind == WorkflowKind.TENDER_ANALYZE:
        on_progress(ProgressEvent(stage="done", detail="招标要求解析完成", percent=100))
        return WorkflowResult(message=_outline_message(outline))

    ingestion_report = None
    if kind == WorkflowKind.DOCUMENT_PIPELINE:
        ingest_workspace = workspace / "knowledge_ingest"
        ingest_source = _materialize_named_source(source, ingest_workspace)
        ingestion_report = await ingest_document(
            ingest_source, ingest_workspace, logger, on_progress
        )

    result = await generate_from_tender(
        outline=outline,
        selected_headings=tuple(section.heading for section in outline.sections),
        qdrant_url=QDRANT_URL,
        top_k=8,
        logger=logger,
        on_progress=on_progress,
    )
    name = f"{Path(source.name).stem}_投标文件.docx"
    entry = _save_result(session, result, name)
    generated = _generation_result(
        entry, result.verification.citation_coverage,
        result.verification.number_conflicts,
    )
    if ingestion_report is None:
        return generated
    return generated.model_copy(update={"message": (
        f"连续任务已完成：解析 {len(candidates)} 条招标要求，"
        f"入库 {ingestion_report.chunk_count} 个切片；{generated.message}"
    )})


async def _search_knowledge(instruction: str, on_progress: ProgressSink) -> WorkflowResult:
    on_progress(ProgressEvent(stage="retrieving", detail="正在检索 Qdrant 与原文事实库", percent=25))
    searcher = EvidenceSearcher(QDRANT_URL, settings.database_url)
    try:
        evidences = await searcher.search(RetrievalQuery(question=instruction, top_k=6))
    finally:
        await searcher.aclose()
    if not evidences:
        return WorkflowResult(message="知识库没有找到足够相关的可引用内容。")
    lines = [
        f"[E{index}] {' / '.join(item.section_path)} · {item.locator}\n{item.normalized_text}"
        for index, item in enumerate(evidences, start=1)
    ]
    on_progress(ProgressEvent(stage="done", detail=f"检索完成，返回 {len(lines)} 条证据", percent=100))
    return WorkflowResult(message="知识库检索结果：\n\n" + "\n\n".join(lines))


def _selected_word(session: Session, file_ids: list[str] | None) -> WorkflowSource:
    entries = _context_entries(session, file_ids)
    if not entries:
        raise ValueError("请先在左侧选择要加入知识库的 Word 文档")
    entry = entries[0]
    return WorkflowSource(path=entry.docx_path().resolve(), name=entry.name)


def _tender_source(
    session: Session, file_ids: list[str] | None, asset_ids: list[str]
) -> WorkflowSource:
    for asset_id in reversed(asset_ids):
        asset = session.assets.get(asset_id)
        if asset and asset.kind == "reference" and asset.extension.lower() in _ALLOWED_TENDER_SUFFIXES:
            return WorkflowSource(path=session.asset_path(asset_id).resolve(), name=asset.name)
    if file_ids:
        entries = _context_entries(session, file_ids)
        if entries:
            return WorkflowSource(path=entries[0].docx_path().resolve(), name=entries[0].name)
    references = [asset for asset in session.assets.values()
                  if asset.kind == "reference" and asset.extension.lower() in _ALLOWED_TENDER_SUFFIXES]
    if references:
        asset = references[-1]
        return WorkflowSource(path=session.asset_path(asset.asset_id).resolve(), name=asset.name)
    entries = _context_entries(session, None)
    if entries:
        return WorkflowSource(path=entries[0].docx_path().resolve(), name=entries[0].name)
    raise ValueError("请先选择 Word，或在本轮对话中附加 PDF 招标文件")


def _context_entries(session: Session, file_ids: list[str] | None) -> list[FileEntry]:
    if file_ids:
        return [session.files[file_id] for file_id in file_ids if file_id in session.files]
    return list(reversed(session.files.values()))[:1]


def _materialize_named_source(source: WorkflowSource, workspace: Path) -> Path:
    workspace.mkdir(parents=True, exist_ok=True)
    destination = workspace / f"{Path(source.name).stem}.docx"
    if destination == source.path:
        return source.path
    try:
        destination.hardlink_to(source.path)
    except OSError:
        shutil.copyfile(source.path, destination)
    return destination


def _save_result(session: Session, result: GenerationResult, filename: str) -> FileEntry:
    entry = session.add_file(filename)
    try:
        render_document(result, entry.docx_path(1))
        entry.add_version("AI 基于知识库生成")
        return entry
    except Exception:
        session.remove_file(entry.file_id)
        shutil.rmtree(entry.root, ignore_errors=True)
        raise


def _generation_result(entry: FileEntry, coverage: float, conflicts: int) -> WorkflowResult:
    return WorkflowResult(
        message=(
            f"已生成《{entry.name}》，文件已出现在左侧文档列表。"
            f"引用覆盖率 {coverage * 100:.0f}%，数字未溯源 {conflicts} 处。"
        ),
        output_file_id=entry.file_id,
        output_version=entry.current_version,
    )


def _outline_message(outline: TenderOutline) -> str:
    sections = "\n".join(
        f"{index}. {section.heading}（{len(section.requirements)} 条要求）"
        for index, section in enumerate(outline.sections, start=1)
    )
    return (
        f"已解析《{outline.source_filename}》。\n"
        f"项目：{outline.profile.project_name or '待确认'}\n"
        f"废标风险：{len(outline.disqualifying_risks)} 条\n\n"
        f"建议应答章节：\n{sections}"
    )


__all__ = ["execute_workflow"]
