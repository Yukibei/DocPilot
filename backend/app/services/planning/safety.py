"""规划对话安全护栏。"""
from __future__ import annotations

import re

_EXECUTION_CLAIM_RE = re.compile(
    r"(✅\s*已执行|生成新版本|状态\s*=\s*executed|\[计划\s+p_[0-9a-f]+)",
    re.IGNORECASE,
)

_UNEMITTED_PLAN_RE = re.compile(
    r"(我来|现在|准备|将要|好的)?.{0,8}(提交|生成|创建).{0,8}(修改)?计划|emit_plan",
    re.IGNORECASE,
)

EXECUTION_CLAIM_CORRECTION = (
    "系统纠正：你刚才用普通文本声称已经执行或生成新版本，这是禁止的。"
    "你不能直接修改文档，也不能编造计划状态。"
    "如果用户需求明确，必须调用 emit_plan 提交结构化计划；"
    "如果还缺信息，只能提出澄清问题。"
)

UNEMITTED_PLAN_CORRECTION = (
    "系统纠正：你刚才用普通文本描述要提交计划，但没有调用 emit_plan。"
    "不要输出分析过程、备选方案推演或工具调用意图。"
    "如果用户需求明确，必须立即调用 emit_plan 提交结构化计划；"
    "如果意图明确但参数有歧义，也要调用 emit_plan 并把问题写入 missing_info；"
    "只有连基本意图都不明确时才可直接向用户提问。"
)

IGNORED_EXECUTION_CLAIM = (
    "（系统已忽略一条没有结构化计划支撑的执行声称；它不代表文档已修改。）"
)

IGNORED_UNEMITTED_PLAN = (
    "（系统已忽略一条未提交结构化计划的规划话术；它不代表已生成可执行计划。）"
)


def looks_like_execution_claim(text: str) -> bool:
    """识别没有真实计划/执行支撑的高风险执行声称。"""
    return bool(_EXECUTION_CLAIM_RE.search(text))


def looks_like_unemitted_plan_text(text: str) -> bool:
    """识别模型说要提交计划但没有真正调用 emit_plan 的卡死输出。"""
    return bool(_UNEMITTED_PLAN_RE.search(text))
