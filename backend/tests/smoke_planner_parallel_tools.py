"""规划器工具调用并行执行冒烟测试。"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.services import planner
from app.services.planning.tool_runner import ToolCallRequest, run_tool_calls_parallel
from app.services.store import store


def test_runner_parallel_order() -> None:
    calls = [
        ToolCallRequest(index=0, call_id="call_a", name="slow_a", args={"delay": 0.25}),
        ToolCallRequest(index=1, call_id="call_b", name="fast_b", args={"delay": 0.05}),
        ToolCallRequest(index=2, call_id="call_c", name="fast_c", args={"delay": 0.05}),
    ]
    started: list[str] = []

    def fake_runner(_session, name: str, args: dict) -> str:
        started.append(name)
        time.sleep(float(args["delay"]))
        return f"result:{name}"

    t0 = time.perf_counter()
    results = run_tool_calls_parallel(None, calls, runner=fake_runner)
    elapsed = time.perf_counter() - t0

    assert elapsed < 0.33, f"工具调用未并行执行，耗时 {elapsed:.3f}s"
    assert [r.call_id for r in results] == ["call_a", "call_b", "call_c"]
    assert [r.name for r in results] == ["slow_a", "fast_b", "fast_c"]
    assert [r.content for r in results] == [
        "result:slow_a",
        "result:fast_b",
        "result:fast_c",
    ]
    assert sorted(started) == ["fast_b", "fast_c", "slow_a"]


def test_planner_parallel_tool_messages() -> None:
    old_chat_stream = planner.llm.chat_stream
    old_run_tool = planner._run_tool
    old_steps = settings.tool_loop_max_steps
    captured_messages: list[list[dict]] = []

    def tool_call(index: int, call_id: str, name: str, args: str):
        return SimpleNamespace(
            index=index,
            id=call_id,
            function=SimpleNamespace(name=name, arguments=args),
        )

    first_stream = [
        SimpleNamespace(choices=[
            SimpleNamespace(delta=SimpleNamespace(content=None, tool_calls=[
                tool_call(0, "call_slow", "read_blocks", '{"delay":0.25}'),
                tool_call(1, "call_fast", "search_text", '{"delay":0.05}'),
                tool_call(2, "call_fmt", "read_formats", '{"delay":0.05}'),
            ]))
        ])
    ]
    second_stream = [
        SimpleNamespace(choices=[
            SimpleNamespace(delta=SimpleNamespace(content="完成", tool_calls=None))
        ])
    ]
    streams = [first_stream, second_stream]

    def fake_chat_stream(messages, tools=None, temperature=0.2):
        captured_messages.append([dict(m) for m in messages])
        return streams.pop(0)

    def fake_run_tool(_session, name: str, args: dict) -> str:
        time.sleep(float(args["delay"]))
        return f"result:{name}"

    try:
        planner.llm.chat_stream = fake_chat_stream
        planner._run_tool = fake_run_tool
        settings.tool_loop_max_steps = 2
        session = store.create_session()

        t0 = time.perf_counter()
        events = list(planner.run_planner(session, "请读取多个位置"))
        elapsed = time.perf_counter() - t0
    finally:
        planner.llm.chat_stream = old_chat_stream
        planner._run_tool = old_run_tool
        settings.tool_loop_max_steps = old_steps

    assert elapsed < 0.33, f"planner 未并行执行多个工具调用，耗时 {elapsed:.3f}s"
    assert events[-1] == {"event": "final_text", "data": {"text": "完成"}}
    second_messages = captured_messages[1]
    tool_messages = [m for m in second_messages if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == [
        "call_slow",
        "call_fast",
        "call_fmt",
    ]
    assert [m["content"] for m in tool_messages] == [
        "result:read_blocks",
        "result:search_text",
        "result:read_formats",
    ]


def test_planner_retries_unemitted_plan_text() -> None:
    old_chat_stream = planner.llm.chat_stream
    old_steps = settings.tool_loop_max_steps
    captured_messages: list[list[dict]] = []

    def tool_call(index: int, call_id: str, name: str, args: str):
        return SimpleNamespace(
            index=index,
            id=call_id,
            function=SimpleNamespace(name=name, arguments=args),
        )

    plan_json = (
        '{"summary":"需要用户确认目标位置","operations":[],'
        '"missing_info":[{"key":"target","question":"请选择目标位置",'
        '"kind":"text","options":[],"required":true}],"risk_notes":""}'
    )
    first_stream = [
        SimpleNamespace(choices=[
            SimpleNamespace(delta=SimpleNamespace(
                content="我已经找到位置，现在我来提交计划。", tool_calls=None
            ))
        ])
    ]
    second_stream = [
        SimpleNamespace(choices=[
            SimpleNamespace(delta=SimpleNamespace(content=None, tool_calls=[
                tool_call(0, "call_plan", "emit_plan", plan_json),
            ]))
        ])
    ]
    streams = [first_stream, second_stream]

    def fake_chat_stream(messages, tools=None, temperature=0.2):
        captured_messages.append([dict(m) for m in messages])
        return streams.pop(0)

    try:
        planner.llm.chat_stream = fake_chat_stream
        settings.tool_loop_max_steps = 2
        session = store.create_session()

        events = list(planner.run_planner(session, "在批准文字后面写上已批准"))
    finally:
        planner.llm.chat_stream = old_chat_stream
        settings.tool_loop_max_steps = old_steps

    assert any(ev["event"] == "status" and ev["data"]["stage"] == "plan_invalid" for ev in events)
    assert events[-1]["event"] == "plan", events
    assert events[-1]["data"]["plan"]["missing_info"][0]["key"] == "target"
    assert "emit_plan" in captured_messages[1][-1]["content"]
    assert "没有调用" in captured_messages[1][-1]["content"]


def main() -> None:
    test_runner_parallel_order()
    test_planner_parallel_tool_messages()
    test_planner_retries_unemitted_plan_text()
    print("[OK] planner tool_calls 并行执行且结果顺序正确")


if __name__ == "__main__":
    main()
