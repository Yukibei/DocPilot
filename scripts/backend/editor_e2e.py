"""编辑器真实文档生成链路验收。"""
from __future__ import annotations

import io
import sys
import time
from pathlib import Path
from typing import Generic, Literal, TypeVar

import httpx
from docx import Document
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings

T = TypeVar("T")
OUTPUT_DIR = ROOT / "output" / "editor-acceptance"
BASE_URL = "http://127.0.0.1:8001/api"
MARKERS = ("项目验收周报", "本周完成文档智能生成链路验证", "下周继续优化预览与版本管理")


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
    text_chars: int


class PlanEvent(BaseModel):
    plan_id: str


class ErrorEvent(BaseModel):
    message: str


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


def read_plan_id(response: httpx.Response) -> str:
    event = ""
    data = ""
    for line in response.iter_lines():
        if line.startswith("event: "):
            event = line[7:].strip()
        elif line.startswith("data: "):
            data += line[6:]
        elif not line and data:
            if event == "error":
                raise RuntimeError(ErrorEvent.model_validate_json(data).message)
            if event == "plan":
                return PlanEvent.model_validate_json(data).plan_id
            event, data = "", ""
    raise RuntimeError("模型响应结束，但没有生成可执行计划")


def wait_for_job(client: httpx.Client, sid: str, job_id: str) -> JobResult:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        job = unwrap(client.get(f"/sessions/{sid}/jobs/{job_id}"), JobResult)
        print(f"job={job_id} status={job.status}", flush=True)
        if job.status == "succeeded":
            return job
        if job.status == "failed":
            raise RuntimeError(job.error or "文档后台任务失败")
        time.sleep(1)
    raise TimeoutError("等待文档后台任务超过 180 秒")


def validate_docx(content: bytes) -> None:
    document = Document(io.BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    missing = [marker for marker in MARKERS if marker not in text]
    if missing:
        raise RuntimeError("DOCX 正文缺少验收文本：" + "、".join(missing))


def main() -> None:
    headers = {"X-Api-Key": settings.docpilot_api_key} if settings.docpilot_api_key else {}
    with httpx.Client(
        base_url=BASE_URL,
        headers=headers,
        timeout=180,
        trust_env=False,
    ) as client:
        session = unwrap(client.post("/sessions"), SessionResult)
        sid = session.session_id
        document = unwrap(
            client.post(f"/sessions/{sid}/files/create", params={"name": "真实链路验收.docx"}),
            FileResult,
        )
        reference = unwrap(
            client.post(
                f"/sessions/{sid}/assets/references",
                files={"files": ("验收资料.md", "# 验收依据\n生成项目周报并保留版本记录。", "text/markdown")},
            ),
            list[AssetResult],
        )[0]
        instruction = (
            "读取本轮参考资料，在当前空白 Word 文档末尾写入以下三段，文字必须原样保留：\n"
            "项目验收周报\n本周完成文档智能生成链路验证。\n下周继续优化预览与版本管理。"
        )
        with client.stream(
            "POST",
            f"/sessions/{sid}/chat",
            json={"message": instruction, "asset_ids": [reference.asset_id]},
        ) as response:
            response.raise_for_status()
            plan_id = read_plan_id(response)
        confirmed = unwrap(
            client.post(
                f"/sessions/{sid}/plans/{plan_id}/confirm",
                json={"answers": {}, "async_mode": True, "execution_mode": "direct"},
            ),
            ConfirmResult,
        )
        if not confirmed.queued or not confirmed.job_id:
            raise RuntimeError("计划未进入后台执行队列")
        wait_for_job(client, sid, confirmed.job_id)
        files = unwrap(client.get(f"/sessions/{sid}/files"), list[FileResult])
        latest = next(item for item in files if item.file_id == document.file_id)
        if latest.current_version < 2:
            raise RuntimeError("后台任务完成，但未生成 DOCX 新版本")
        download = client.get(
            f"/sessions/{sid}/files/{document.file_id}/download",
            params={"version": latest.current_version},
        )
        download.raise_for_status()
        validate_docx(download.content)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        output = OUTPUT_DIR / f"{sid}_v{latest.current_version}.docx"
        output.write_bytes(download.content)
        print(f"PASS sid={sid} file={document.file_id} version=v{latest.current_version}")
        print(f"DOCX={output}")


if __name__ == "__main__":
    main()
