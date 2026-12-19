"""LLM 重试、fallback 与断路器冒烟测试（不访问真实 API）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.services import llm
from app.services.planning.context import history_messages
from app.services.planning.safety import (
    looks_like_execution_claim,
    looks_like_unemitted_plan_text,
)
from app.services.session.entities import Session


class RetryableFailure(Exception):
    status_code = 503


class _Message:
    def __init__(self, content: str):
        self.content = content


class _Choice:
    def __init__(self, content: str):
        self.message = _Message(content)


class _Response:
    def __init__(self, content: str):
        self.choices = [_Choice(content)]


class _Completions:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.stream_marker = object()

    def create(self, model: str, **kwargs):
        self.calls.append(model)
        if model == "primary":
            raise RetryableFailure("模拟 503")
        if kwargs.get("stream"):
            return self.stream_marker
        return _Response(f'{{"model":"{model}"}}')


class _Client:
    def __init__(self, completions: _Completions) -> None:
        self.chat = type("Chat", (), {"completions": completions})()


def main() -> None:
    assert looks_like_execution_claim("✅ 已执行：生成新版本：A.doc → v2")
    assert looks_like_execution_claim("[计划 p_abc123 状态=executed] 已完成")
    assert not looks_like_execution_claim("我需要先确认目标位置，请选择具体章节。")
    assert looks_like_unemitted_plan_text("好的，我来提交计划。")
    assert not looks_like_unemitted_plan_text("我需要先确认目标位置，请选择具体章节。")
    sess = Session("s_guard", Path("."))
    sess.add_message(
        "assistant",
        "✅ 已执行：生成新版本：源.doc → v4\n生成新版本：目标.doc → v2",
    )
    sess.add_message("assistant", "我已经找到位置，现在我来提交计划。")
    hist = history_messages(sess)
    assert "已忽略" in hist[-2]["content"], hist[-2]
    assert "未提交" in hist[-1]["content"], hist[-1]

    old_values = {
        "openai_api_key": settings.openai_api_key,
        "openai_model": settings.openai_model,
        "openai_plan_model": settings.openai_plan_model,
        "openai_fast_model": settings.openai_fast_model,
        "llm_max_retries": settings.llm_max_retries,
        "llm_retry_backoff_seconds": settings.llm_retry_backoff_seconds,
        "llm_circuit_failure_threshold": settings.llm_circuit_failure_threshold,
        "llm_circuit_cooldown_seconds": settings.llm_circuit_cooldown_seconds,
    }
    old_client = llm._client
    completions = _Completions()
    try:
        settings.openai_api_key = "test-key"
        settings.openai_model = "default"
        settings.openai_plan_model = "primary"
        settings.openai_fast_model = "fast"
        settings.llm_max_retries = 0
        settings.llm_retry_backoff_seconds = 0
        settings.llm_circuit_failure_threshold = 1
        settings.llm_circuit_cooldown_seconds = 60
        llm.reset_circuit_state()
        llm._client = lambda: _Client(completions)

        messages = [{"role": "user", "content": "返回 JSON"}]
        data = llm.chat_json(messages, model=settings.plan_model)
        assert data["model"] == "default", data
        assert completions.calls == ["primary", "default"], completions.calls

        completions.calls.clear()
        data = llm.chat_json(messages, model=settings.plan_model)
        assert data["model"] == "default", data
        assert completions.calls == ["default"], "熔断后应跳过 primary"

        llm.reset_circuit_state()
        completions.calls.clear()
        stream = llm.chat_stream(messages)
        assert stream is completions.stream_marker
        assert completions.calls == ["primary", "default"], completions.calls
    finally:
        llm._client = old_client
        llm.reset_circuit_state()
        for key, value in old_values.items():
            setattr(settings, key, value)

    print("[OK] LLM fallback/断路器冒烟测试通过")


if __name__ == "__main__":
    main()
