"""Agent Run 断线续接、计划确认与 DOCX 输出回归。"""
from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path
from typing import Generic, Literal, TypeVar

import httpx
from docx import Document
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings
from app.models.plan import EditPlan
from app.models.store import SessionBrief

T = TypeVar("T")
BASE_URL = "http://127.0.0.1:8001/api"
MARKER = "断线恢复验收记录"


class Envelope(BaseModel, Generic[T]):
    code: int
    msg: str = ""
    data: T


class SessionResult(BaseModel):
    session_id: str


class FileResult(BaseModel):
    file_id: str
    name: str
    current_version: int


class AssetResult(BaseModel):
    asset_id: str


class RunResult(BaseModel):
    run_id: str
    status: str
    last_event_seq: int = 0


class RunEventData(BaseModel):
    stage: str = ""
    detail: str = ""
    activity_status: str = ""
    text: str = ""
    plan_id: str = ""
    plan: EditPlan | None = None
    assistant_text: str = ""
    message: str = ""


class RunEvent(BaseModel):
    seq: int
    name: str
    data: RunEventData


class ConfirmResult(BaseModel):
    queued: bool = False
    job_id: str = ""


class JobResult(BaseModel):
    status: Literal["queued", "running", "succeeded", "failed"]
    error: str = ""


def unwrap(response: httpx.Response, model_type: type[T]) -> T:
    response.raise_for_status()
    envelope = Envelope[model_type].model_validate(response.json())
    if envelope.code != 0:
        raise RuntimeError(envelope.msg or f"API 错误：{envelope.code}")
    return envelope.data


def iter_sse(response: httpx.Response):
    seq = 0
    name = "message"
    data = ""
    for line in response.iter_lines():
        if line.startswith("id: "):
            seq = int(line[4:].strip())
        elif line.startswith("event: "):
            name = line[7:].strip()
        elif line.startswith("data: "):
            data += line[6:]
        elif not line and data:
            yield RunEvent(
                seq=seq,
                name=name,
                data=RunEventData.model_validate(json.loads(data)),
            )
            seq, name, data = 0, "message", ""


def wait_job(client: httpx.Client, sid: str, job_id: str) -> None:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        job = unwrap(client.get(f"/sessions/{sid}/jobs/{job_id}"), JobResult)
        if job.status == "succeeded":
            return
        if job.status == "failed":
            raise RuntimeError(job.error or "执行失败")
        time.sleep(0.5)
    raise TimeoutError("等待执行任务超过 180 秒")


def main() -> None:
    headers = {"X-Api-Key": settings.docpilot_api_key} if settings.docpilot_api_key else {}
    with httpx.Client(base_url=BASE_URL, headers=headers, timeout=300, trust_env=False) as client:
        sid = unwrap(client.post("/sessions"), SessionResult).session_id
        target = unwrap(
            client.post(f"/sessions/{sid}/files/create", params={"name": "Agent Run 验收.docx"}),
            FileResult,
        )
        reference = unwrap(
            client.post(
                f"/sessions/{sid}/assets/references",
                files={"files": (
                    "验收资料.md",
                    f"# 验收依据\n{MARKER}\n任务必须支持断线后继续读取真实事件。",
                    "text/markdown",
                )},
            ),
            list[AssetResult],
        )[0]
        instruction = (
            "完整读取本轮参考资料，把标题和两条验收依据忠实写入当前空白 Word，"
            f"必须保留原文“{MARKER}”，不要自拟内容。"
        )
        run = unwrap(
            client.post(
                f"/sessions/{sid}/runs",
                json={"message": instruction, "asset_ids": [reference.asset_id]},
            ),
            RunResult,
        )

        cursor = 0
        first_events: list[RunEvent] = []
        with client.stream("GET", f"/sessions/{sid}/runs/{run.run_id}/events?after=0") as response:
            response.raise_for_status()
            for event in iter_sse(response):
                first_events.append(event)
                cursor = event.seq
                print(f"首次连接 seq={event.seq} event={event.name} stage={event.data.stage}")
                if event.name == "token" or event.data.stage in (
                    "locate_reference_section", "read_reference_section"
                ):
                    break
        if cursor == 0:
            raise RuntimeError("首次 SSE 没有返回持久事件序号")

        unwrap(client.get("/sessions"), list[SessionBrief])
        unwrap(client.get(f"/sessions/{sid}"), SessionBrief)
        listed = unwrap(client.get(f"/sessions/{sid}/runs"), list[RunResult])
        if not any(item.run_id == run.run_id for item in listed):
            raise RuntimeError("断开 SSE 后 Agent Run 未保留")

        resumed: list[RunEvent] = []
        with client.stream(
            "GET", f"/sessions/{sid}/runs/{run.run_id}/events?after={cursor}"
        ) as response:
            response.raise_for_status()
            for event in iter_sse(response):
                if event.seq <= cursor:
                    raise RuntimeError("续接返回了已消费事件")
                resumed.append(event)
                cursor = event.seq
                print(f"续接 seq={event.seq} event={event.name} stage={event.data.stage}")
        plan_event = next((event for event in resumed if event.name == "plan"), None)
        if plan_event is None or not plan_event.data.plan_id or plan_event.data.plan is None:
            raise RuntimeError("续接后没有收到结构化计划")
        if not any(event.name == "token" for event in [*first_events, *resumed]):
            raise RuntimeError("Agent Run 没有实时模型文本 token")

        confirmed = unwrap(
            client.post(
                f"/sessions/{sid}/plans/{plan_event.data.plan_id}/confirm",
                json={"answers": {}, "async_mode": True, "execution_mode": "direct"},
            ),
            ConfirmResult,
        )
        wait_job(client, sid, confirmed.job_id)
        files = unwrap(client.get(f"/sessions/{sid}/files"), list[FileResult])
        latest = next(item for item in files if item.file_id == target.file_id)
        download = client.get(
            f"/sessions/{sid}/files/{target.file_id}/download",
            params={"version": latest.current_version},
        )
        download.raise_for_status()
        document = Document(io.BytesIO(download.content))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        if MARKER not in text or latest.current_version < 2:
            raise RuntimeError("Agent Run 执行后 DOCX 内容或版本不正确")
        print(f"PASS sid={sid} run={run.run_id} last_seq={cursor} version=v{latest.current_version}")


if __name__ == "__main__":
    main()
