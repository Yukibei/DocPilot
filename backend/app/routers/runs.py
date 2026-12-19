"""持久化 Agent Run 创建、恢复、事件订阅和取消接口。"""
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.models.agent_run import AgentRun, AgentRunEvent, run_brief
from app.models.api import ChatRequest, fail, ok, require_api_key
from app.services.agent_runs import agent_runs
from app.services.store import store

router = APIRouter(
    prefix="/api/sessions/{sid}/runs",
    tags=["agent-runs"],
    dependencies=[Depends(require_api_key)],
)
_TERMINAL = frozenset({"waiting_confirmation", "completed", "failed", "cancelled"})


def _session(sid: str):
    session = store.get(sid)
    if session is None:
        raise fail(4001, "会话不存在", 404)
    return session


def _run(sid: str, run_id: str) -> tuple[object, AgentRun]:
    session = _session(sid)
    run = session.runs.get(run_id)
    if run is None:
        raise fail(4001, "Agent Run 不存在", 404)
    return session, run


@router.post("")
def create_run(sid: str, body: ChatRequest):
    session = _session(sid)
    if not session.files:
        raise fail(1001, "请先创建或上传一个 Word 文档")
    for asset_id in body.asset_ids:
        if asset_id not in session.assets:
            raise fail(1001, f"附件不存在: {asset_id}")
    for file_id in body.context_file_ids or []:
        if file_id not in session.files:
            raise fail(1001, f"上下文文档不存在: {file_id}")
    return ok(run_brief(agent_runs.submit(session, body)).model_dump())


@router.get("")
def list_runs(sid: str):
    session = _session(sid)
    runs = sorted(session.runs.values(), key=lambda item: item.created_at, reverse=True)
    return ok([run_brief(run).model_dump() for run in runs[:100]])


@router.post("/{run_id}/cancel")
def cancel_run(sid: str, run_id: str):
    session, run = _run(sid, run_id)
    return ok(run_brief(agent_runs.cancel(session, run)).model_dump())


@router.get("/{run_id}/events")
def run_events(sid: str, run_id: str, after: int = 0):
    _run(sid, run_id)

    def stream():
        cursor = max(0, after)
        idle_ticks = 0
        while True:
            _, current = _run(sid, run_id)
            pending = [event for event in current.events if event.seq > cursor]
            for event in pending:
                cursor = event.seq
                yield _sse(event)
            if current.status in _TERMINAL and not pending:
                return
            idle_ticks += 1
            if idle_ticks % 40 == 0:
                yield ": keep-alive\n\n"
            time.sleep(0.25)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse(event: AgentRunEvent) -> str:
    payload = event.model_dump(exclude={"seq", "event", "ts"}, exclude_none=True)
    return (
        f"id: {event.seq}\n"
        f"event: {event.event}\n"
        f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
    )


__all__ = ["router"]
