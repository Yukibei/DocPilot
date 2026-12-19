"""规划器工具调用并行执行封装。"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from app.services.session.entities import Session

_LOG = logging.getLogger(__name__)

ToolRunner = Callable[[Session | None, str, dict[str, object]], str]


@dataclass(frozen=True)
class ToolCallRequest:
    index: int
    call_id: str
    name: str
    args: dict[str, object]


@dataclass(frozen=True)
class ToolCallResult:
    index: int
    call_id: str
    name: str
    content: str
    error: str = ""


def run_tool_calls_parallel(
    session: Session | None,
    calls: list[ToolCallRequest],
    runner: ToolRunner,
    max_workers: int | None = None,
) -> list[ToolCallResult]:
    """并行执行工具调用，返回顺序严格按输入 calls 顺序。"""
    if not calls:
        return []

    _ensure_file_logger()
    started = time.perf_counter()
    workers = max_workers or min(len(calls), 8)
    results_by_index: dict[int, ToolCallResult] = {}
    failures: list[str] = []

    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {
            executor.submit(_run_one, session, call, runner): call
            for call in calls
        }
        for future in as_completed(future_map):
            call = future_map[future]
            result = future.result()
            results_by_index[call.index] = result
            if result.error:
                failures.append(f"{call.call_id}/{call.name}: {result.error}")

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if failures:
        _LOG.warning(
            "planner_tool_calls count=%d elapsed_ms=%d failures=%d detail=%s",
            len(calls),
            elapsed_ms,
            len(failures),
            "；".join(failures[:5]),
        )
    else:
        _LOG.info(
            "planner_tool_calls count=%d elapsed_ms=%d failures=0",
            len(calls),
            elapsed_ms,
        )

    return [results_by_index[call.index] for call in calls]


def _run_one(session: Session | None, call: ToolCallRequest, runner: ToolRunner) -> ToolCallResult:
    try:
        content = runner(session, call.name, call.args)
        return ToolCallResult(
            index=call.index,
            call_id=call.call_id,
            name=call.name,
            content=str(content),
        )
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        return ToolCallResult(
            index=call.index,
            call_id=call.call_id,
            name=call.name,
            content=f"错误：工具执行失败：{message}",
            error=message,
        )


def _ensure_file_logger() -> None:
    for handler in _LOG.handlers:
        if getattr(handler, "_docpilot_planner_tools", False):
            return
    log_dir = Path(__file__).resolve().parents[4] / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_dir / "backend-planner-tools.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    handler._docpilot_planner_tools = True  # type: ignore[attr-defined]
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    _LOG.addHandler(handler)
    _LOG.setLevel(logging.INFO)
