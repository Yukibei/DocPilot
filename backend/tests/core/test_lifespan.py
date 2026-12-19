from __future__ import annotations

import asyncio
import logging

import pytest
from fastapi import FastAPI

from app.core.lifespan import LifespanHooks, build_lifespan
from app.services.store import store


@pytest.fixture(autouse=True)
def disable_legacy_store_initialization(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "initialize", lambda: None)


def _run_lifespan(hooks: LifespanHooks, events: list[str]) -> None:
    async def scenario() -> None:
        async with build_lifespan(hooks)(FastAPI()):
            events.append("running")

    asyncio.run(scenario())


def test_startup_failure_cleans_successful_hooks_in_reverse_order() -> None:
    events: list[str] = []

    async def start_one(app: FastAPI) -> None:
        events.append("start-one")

    async def start_two(app: FastAPI) -> None:
        events.append("start-two")

    async def start_three(app: FastAPI) -> None:
        events.append("start-three")
        raise RuntimeError("startup-three")

    async def stop_one(app: FastAPI) -> None:
        events.append("stop-one")

    async def stop_two(app: FastAPI) -> None:
        events.append("stop-two")

    async def stop_three(app: FastAPI) -> None:
        events.append("stop-three")

    hooks = LifespanHooks(
        startup=(start_one, start_two, start_three),
        shutdown=(stop_one, stop_two, stop_three),
    )

    with pytest.raises(RuntimeError, match="startup-three"):
        _run_lifespan(hooks, events)

    assert events == ["start-one", "start-two", "start-three", "stop-two", "stop-one"]


def test_all_shutdown_hooks_run_when_multiple_hooks_fail() -> None:
    events: list[str] = []

    async def start_one(app: FastAPI) -> None:
        events.append("start-one")

    async def start_two(app: FastAPI) -> None:
        events.append("start-two")

    async def stop_one(app: FastAPI) -> None:
        events.append("stop-one")
        raise RuntimeError("stop-one-failed")

    async def stop_two(app: FastAPI) -> None:
        events.append("stop-two")
        raise ValueError("stop-two-failed")

    hooks = LifespanHooks(
        startup=(start_one, start_two),
        shutdown=(stop_one, stop_two),
    )

    with pytest.raises(ExceptionGroup) as captured:
        _run_lifespan(hooks, events)

    assert events == ["start-one", "start-two", "running", "stop-two", "stop-one"]
    assert [str(error) for error in captured.value.exceptions] == [
        "stop-two-failed",
        "stop-one-failed",
    ]


def test_normal_shutdown_is_reverse_order_and_successes_are_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    events: list[str] = []

    async def start_one(app: FastAPI) -> None:
        events.append("start-one")

    async def start_two(app: FastAPI) -> None:
        events.append("start-two")

    async def stop_one(app: FastAPI) -> None:
        events.append("stop-one")

    async def stop_two(app: FastAPI) -> None:
        events.append("stop-two")

    hooks = LifespanHooks(
        startup=(start_one, start_two),
        shutdown=(stop_one, stop_two),
    )

    with caplog.at_level(logging.INFO, logger="app.core.lifespan"):
        _run_lifespan(hooks, events)

    assert events == ["start-one", "start-two", "running", "stop-two", "stop-one"]
    assert "启动钩子完成 [0]: start_one" in caplog.messages
    assert "启动钩子完成 [1]: start_two" in caplog.messages
    assert "关闭钩子完成 [1]: stop_two" in caplog.messages
    assert "关闭钩子完成 [0]: stop_one" in caplog.messages
