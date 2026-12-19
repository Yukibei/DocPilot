"""规划器：对话 → 工具调用循环 → EditPlan（含校验与重试）。

对外暴露统一的事件流 generator，事件类型：
  {"event": "status", "data": {...}}   阶段提示（读取/检索/校验）
  {"event": "token",  "data": {"text"}} 助手自然语言增量
  {"event": "plan",   "data": {plan_id, plan}} 产出计划
  {"event": "error",  "data": {"message"}}
  {"event": "done",   "data": {...}}
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, Generator, List, Optional

from pydantic import ValidationError

from app.config import settings
from app.models.plan import EditPlan, PlanRecord
from app.prompts import REFINE_USER_TEMPLATE, build_tools
from app.services import llm
from app.services.planning.context import (
    build_system as _build_system,
    get_parsed,
    history_messages as _history_messages,
)
from app.services.planning.safety import (
    EXECUTION_CLAIM_CORRECTION,
    UNEMITTED_PLAN_CORRECTION,
    looks_like_execution_claim,
    looks_like_unemitted_plan_text,
)
from app.services.planning.tool_runner import ToolCallRequest, run_tool_calls_parallel
from app.services.planning.tools import run_tool as _run_tool
from app.services.planning.validation import plan_retry_message, validate_plan as _validate_plan
from app.services.reference_sections import SectionWindow
from app.services.store import Session


_LOG = logging.getLogger(__name__)


# ------------------------------------------------------------------ 校验 ----

def validate_plan(
    session: Session,
    plan: EditPlan,
    user_content: str = "",
    completed_reference_sections: set[tuple[str, str]] | None = None,
) -> List[str]:
    return _validate_plan(
        session, plan, user_content, completed_reference_sections
    )


def run_planner(
    session: Session,
    user_content: str,
    context_file_ids: Optional[List[str]] = None,
) -> Generator[Dict[str, Any], None, None]:
    """核心循环：流式 LLM + 工具执行 + 计划校验重试。"""
    messages: list[LLMMessage] = [
        {"role": "system", "content": _build_system(session, context_file_ids, user_content)},
        *_history_messages(session),
        {"role": "user", "content": user_content},
    ]
    tools = build_tools()
    assistant_text_parts: List[str] = []
    plan_attempts = 0
    reference_ranges: dict[tuple[str, str], list[tuple[int, int]]] = {}
    completed_reference_sections: set[tuple[str, str]] = set()

    for _step in range(settings.tool_loop_max_steps):
        try:
            stream = llm.chat_stream(messages, tools=tools)
        except llm.LLMError as exc:
            yield {"event": "error", "data": {"message": str(exc)}}
            return

        content_parts: List[str] = []
        tool_calls: Dict[int, Dict[str, Any]] = {}
        try:
            for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta is None:
                    continue
                if delta.content:
                    content_parts.append(delta.content)
                    yield {"event": "token", "data": {"text": delta.content}}
                for tc in delta.tool_calls or []:
                    slot = tool_calls.setdefault(
                        tc.index, {"id": "", "name": "", "arguments": ""}
                    )
                    if tc.id:
                        slot["id"] = tc.id
                    if tc.function and tc.function.name:
                        slot["name"] = tc.function.name
                    if tc.function and tc.function.arguments:
                        slot["arguments"] += tc.function.arguments
        except Exception as exc:
            _LOG.exception("模型流式响应读取失败")
            yield {
                "event": "error",
                "data": {"message": llm.MODEL_SERVICE_UNAVAILABLE},
            }
            return

        text = "".join(content_parts)
        if text:
            assistant_text_parts.append(text)

        if not tool_calls:
            # 纯文本回复（追问/说明），本轮结束
            final_text = "\n".join(t for t in assistant_text_parts if t.strip())
            if looks_like_execution_claim(final_text):
                messages.append({"role": "assistant", "content": final_text})
                messages.append({"role": "user", "content": EXECUTION_CLAIM_CORRECTION})
                assistant_text_parts.clear()
                yield {
                    "event": "status",
                    "data": {
                        "stage": "plan_invalid",
                        "detail": "模型试图用普通文本声称已执行，已要求重新生成结构化计划",
                    },
                }
                continue
            if looks_like_unemitted_plan_text(final_text):
                messages.append({"role": "assistant", "content": final_text})
                messages.append({"role": "user", "content": UNEMITTED_PLAN_CORRECTION})
                assistant_text_parts.clear()
                yield {
                    "event": "status",
                    "data": {
                        "stage": "plan_invalid",
                        "detail": "模型描述了提交计划但未调用 emit_plan，已要求重新生成结构化计划",
                    },
                }
                continue
            yield {"event": "final_text", "data": {"text": final_text}}
            return

        # 把assistant(含工具调用)追加进上下文
        messages.append(
            {
                "role": "assistant",
                "content": text or None,
                "tool_calls": [
                    {
                        "id": s["id"] or f"call_{i}",
                        "type": "function",
                        "function": {"name": s["name"], "arguments": s["arguments"]},
                    }
                    for i, s in sorted(tool_calls.items())
                ],
            }
        )

        tool_responses: dict[int, dict[str, str]] = {}
        parallel_calls: list[ToolCallRequest] = []

        for i, slot in sorted(tool_calls.items()):
            name, call_id = slot["name"], slot["id"] or f"call_{i}"
            try:
                args = json.loads(slot["arguments"] or "{}")
            except json.JSONDecodeError:
                tool_responses[i] = {
                    "tool_call_id": call_id,
                    "content": "错误：工具参数不是合法 JSON，请重试",
                }
                continue

            if name == "emit_plan":
                plan_attempts += 1
                try:
                    plan = EditPlan.model_validate(args)
                    errors = validate_plan(
                        session,
                        plan,
                        user_content,
                        completed_reference_sections,
                    )
                except ValidationError as exc:
                    errors = [f"结构校验失败: {exc.errors()[:5]}"]
                    plan = None
                if not errors and plan is not None:
                    plan_id = f"p_{uuid.uuid4().hex[:10]}"
                    record = PlanRecord(plan_id=plan_id, plan=plan)
                    session.add_plan(record)
                    final_text = "\n".join(t for t in assistant_text_parts if t.strip())
                    yield {
                        "event": "plan",
                        "data": {
                            "plan_id": plan_id,
                            "plan": plan.model_dump(),
                            "assistant_text": final_text,
                        },
                    }
                    return
                yield {
                    "event": "status",
                    "data": {"stage": "plan_invalid", "detail": "; ".join(errors)[:300]},
                }
                if plan_attempts >= settings.plan_max_retries:
                    yield {
                        "event": "error",
                        "data": {
                            "message": "多次生成的计划均未通过校验："
                            + "; ".join(errors)[:500]
                            + "。请换一种更精确的说法（如指明具体章节/表格）。"
                        },
                    }
                    return
                tool_responses[i] = {
                    "tool_call_id": call_id,
                    "content": plan_retry_message(errors),
                }
            else:
                yield {
                    "event": "status",
                    "data": {
                        "stage": name,
                        "detail": json.dumps(args, ensure_ascii=False)[:200],
                        "status": "running",
                    },
                }
                parallel_calls.append(
                    ToolCallRequest(index=i, call_id=call_id, name=name, args=args)
                )

        if parallel_calls:
            results = run_tool_calls_parallel(session, parallel_calls, _run_tool)
            calls_by_index = {call.index: call for call in parallel_calls}
            for result in results:
                call = calls_by_index[result.index]
                if result.name == "read_reference_section" and not result.error:
                    _record_reference_read(
                        call.args,
                        result.content,
                        reference_ranges,
                        completed_reference_sections,
                    )
                yield {
                    "event": "status",
                    "data": {
                        "stage": result.name,
                        "detail": "工具执行失败" if result.error else "该处理步骤已完成",
                        "status": "failed" if result.error else "completed",
                    },
                }
                tool_responses[result.index] = {
                    "tool_call_id": result.call_id,
                    "content": result.content[
                        :18000 if result.name == "read_reference_section" else 12000
                    ],
                }

        for i in sorted(tool_responses):
            response = tool_responses[i]
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": response["tool_call_id"],
                    "content": response["content"],
                }
            )

    yield {"event": "error", "data": {"message": "规划步数超限，请把需求拆小或说得更具体"}}


def _record_reference_read(
    args: dict[str, object],
    content: str,
    ranges: dict[tuple[str, str], list[tuple[int, int]]],
    completed: set[tuple[str, str]],
) -> None:
    try:
        window = SectionWindow.model_validate_json(content)
        asset_id = str(args["asset_id"])
        section_start, section_end = (
            int(value) for value in window.section_id.split(":")[1:]
        )
    except (KeyError, ValueError, ValidationError):
        return
    length = section_end - section_start
    end = window.next_cursor if window.next_cursor is not None else length
    key = (asset_id, window.section_id)
    spans = ranges.setdefault(key, [])
    spans.append((window.cursor, end))
    covered_until = 0
    for start, stop in sorted(spans):
        if start > covered_until:
            break
        covered_until = max(covered_until, stop)
    if covered_until >= length:
        completed.add(key)


def run_refine(
    session: Session, record: PlanRecord, answers: Dict[str, str]
) -> Generator[Dict[str, Any], None, None]:
    """用户补答缺参后精化计划（复用主循环）。"""
    user_content = (
        REFINE_USER_TEMPLATE
        .replace("{answers}", json.dumps(answers, ensure_ascii=False))
        .replace("{plan_id}", record.plan_id)
        .replace("{plan_json}", record.plan.model_dump_json())
    )
    yield from run_planner(session, user_content)
