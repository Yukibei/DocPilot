"""规划器上下文构建与解析缓存。"""
from __future__ import annotations

from typing import Optional

from app.models.llm import LLMMessage
from app.prompts import PLANNER_SYSTEM
from app.services import parser
from app.services.planning.safety import (
    IGNORED_EXECUTION_CLAIM,
    IGNORED_UNEMITTED_PLAN,
    looks_like_execution_claim,
    looks_like_unemitted_plan_text,
)
from app.services.store import Session
from app.services.reference_search import build_reference_catalog


def get_parsed(session: Session, file_id: str) -> dict:
    """取当前版本解析缓存，无则解析并缓存。"""
    entry = session.files[file_id]
    v = entry.current_version
    if v not in entry.parse_cache:
        entry.parse_cache[v] = parser.parse_document(
            str(entry.docx_path()), file_id, entry.name
        )
    return entry.parse_cache[v]


def build_system(
    session: Session,
    context_file_ids: Optional[list[str]],
    query: str = "",
) -> str:
    fids = context_file_ids or list(session.files)
    maps = [
        parser.doc_map_for_llm(get_parsed(session, fid))
        for fid in fids
        if fid in session.files
    ]
    assets = [
        f"- {a.asset_id}: {a.name}（{a.content_type}, {a.size} bytes）"
        for a in session.assets.values()
        if a.kind == "image"
    ]
    # 提示词内含大量字面花括号（DSL 示例），不能用 str.format
    return PLANNER_SYSTEM.replace(
        "{doc_maps}", "\n\n".join(maps) if maps else "（尚未上传文件）"
    ).replace(
        "{image_assets}", "\n".join(assets) if assets else "（本会话尚未上传图片）"
    ).replace(
        "{reference_assets}",
        build_reference_catalog(session),
    )


def history_messages(session: Session, limit: int = 20) -> list[LLMMessage]:
    out: list[LLMMessage] = []
    for m in session.messages[-limit:]:
        role = m.role if m.role in ("user", "assistant") else "assistant"
        content = m.content
        if m.plan_id:
            rec = session.plans.get(m.plan_id)
            if rec:
                content += f"\n[计划 {m.plan_id} 状态={rec.status}] {rec.plan.summary}"
        elif role == "assistant" and looks_like_execution_claim(content):
            content = IGNORED_EXECUTION_CLAIM
        elif role == "assistant" and looks_like_unemitted_plan_text(content):
            content = IGNORED_UNEMITTED_PLAN
        out.append({"role": role, "content": content})
    return out
