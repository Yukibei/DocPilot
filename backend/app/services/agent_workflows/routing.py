"""根据用户明确指令选择编辑器跨模块工作流。"""
from __future__ import annotations

from app.services.agent_workflows.models import WorkflowKind


_INGEST_ACTIONS = ("加入", "导入", "存入", "上传到", "放入", "建立索引", "入库")
_SEARCH_ACTIONS = ("查询", "检索", "搜索", "查找", "找一下", "有哪些")
_GENERATE_ACTIONS = ("生成", "编制", "撰写", "制作", "写一份", "起草")
_GENERATE_NEGATIONS = ("不要生成", "不生成", "无需生成", "不需要生成", "先不生成", "暂不生成")
_ANALYZE_ACTIONS = ("解析", "分析", "识别", "提取", "拆解", "梳理")
_TENDER_TERMS = ("招标", "投标", "标书", "技术标", "比选", "废标", "评分办法")
_SEQUENCE_TERMS = ("然后", "之后", "再", "并且", "并", "完成后", "最后")


def _contains_any(message: str, values: tuple[str, ...]) -> bool:
    return any(value in message for value in values)


def _requests_generation(message: str) -> bool:
    return _contains_any(message, _GENERATE_ACTIONS) and not _contains_any(
        message, _GENERATE_NEGATIONS
    )


def detect_workflow(message: str) -> WorkflowKind | None:
    normalized = "".join(message.lower().split())
    mentions_knowledge = "知识库" in normalized
    mentions_tender = _contains_any(normalized, _TENDER_TERMS)

    # 查询是只读动作。即使问题里提到“标书/投标”，也不能被生成工作流抢占。
    if mentions_knowledge and _contains_any(normalized, _SEARCH_ACTIONS):
        return WorkflowKind.KNOWLEDGE_SEARCH
    requests_pipeline = (
        mentions_tender
        and mentions_knowledge
        and _requests_generation(normalized)
        and _contains_any(normalized, _SEQUENCE_TERMS)
        and (
            _contains_any(normalized, _INGEST_ACTIONS)
            or _contains_any(normalized, _ANALYZE_ACTIONS)
        )
    )
    if requests_pipeline:
        return WorkflowKind.DOCUMENT_PIPELINE
    if mentions_knowledge and _contains_any(normalized, _INGEST_ACTIONS):
        return WorkflowKind.KNOWLEDGE_INGEST
    if mentions_tender and _requests_generation(normalized):
        return WorkflowKind.TENDER_GENERATE
    if mentions_tender and _contains_any(normalized, _ANALYZE_ACTIONS):
        return WorkflowKind.TENDER_ANALYZE
    if mentions_knowledge and _requests_generation(normalized):
        return WorkflowKind.KNOWLEDGE_GENERATE
    return None


__all__ = ["detect_workflow"]
