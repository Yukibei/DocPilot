"""使用真实招标 PDF 验收第三章忠实摘要链路。"""
from __future__ import annotations

import io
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

T = TypeVar("T")
BASE_URL = "http://127.0.0.1:8001/api"
SOURCE_PDF = ROOT / "backend/workspace/s_1e0c06fee3/assets/a_88cb30a038.pdf"
OUTPUT_DIR = ROOT / "output/editor-acceptance"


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
    name: str
    text_chars: int


class PlanEvent(BaseModel):
    plan_id: str
    plan: EditPlan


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


def read_plan(response: httpx.Response) -> PlanEvent:
    event = ""
    data = ""
    for line in response.iter_lines():
        if line.startswith("event: "):
            event = line[7:].strip()
        elif line.startswith("data: "):
            data += line[6:]
        elif not line and data:
            if event == "status":
                print(f"阶段：{data}", flush=True)
            elif event == "error":
                raise RuntimeError(ErrorEvent.model_validate_json(data).message)
            elif event == "plan":
                return PlanEvent.model_validate_json(data)
            event, data = "", ""
    raise RuntimeError("模型响应结束，但没有生成可执行计划")


def validate_evidence(plan: EditPlan, asset_id: str) -> None:
    matches = [item for item in plan.source_evidence if item.asset_id == asset_id]
    if len(matches) != 1:
        raise RuntimeError("计划没有且仅有一条对应原 PDF 的来源证据")
    evidence = matches[0]
    if "第三章" not in evidence.section_heading:
        raise RuntimeError(f"来源章节错误：{evidence.section_heading}")
    if evidence.mode != "faithful_summary" or not evidence.coverage_complete:
        raise RuntimeError("计划未声明第三章已完整读取并按忠实摘要处理")
    if not evidence.start_page or not evidence.end_page:
        raise RuntimeError("计划缺少第三章 PDF 页码范围")
    print(
        f"证据：《{evidence.asset_name}》{evidence.section_heading}，"
        f"PDF 第 {evidence.start_page}-{evidence.end_page} 页，已完整读取",
        flush=True,
    )


def wait_for_job(client: httpx.Client, sid: str, job_id: str) -> None:
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        job = unwrap(client.get(f"/sessions/{sid}/jobs/{job_id}"), JobResult)
        print(f"执行：{job.status}", flush=True)
        if job.status == "succeeded":
            return
        if job.status == "failed":
            raise RuntimeError(job.error or "文档后台任务失败")
        time.sleep(1)
    raise TimeoutError("等待文档任务超过 300 秒")


def document_text(content: bytes) -> str:
    document = Document(io.BytesIO(content))
    paragraphs = [paragraph.text for paragraph in document.paragraphs]
    cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    return "\n".join(paragraphs + cells)


def validate_content(text: str) -> None:
    required = (
        "形式评审", "资格评审", "响应性评审", "商务", "35",
        "技术", "15", "投标报价", "50", "六随机五区间", "评标方法", "程序",
    )
    missing = [keyword for keyword in required if keyword not in text]
    if missing:
        raise RuntimeError("DOCX 未完整覆盖第三章关键内容：" + "、".join(missing))
    if len(text) < 2500:
        raise RuntimeError(f"DOCX 摘要过短，无法覆盖评分细项：{len(text)} 字符")


def main() -> None:
    if len(sys.argv) > 1:
        existing = Path(sys.argv[1])
        content = existing.read_bytes()
        text = document_text(content)
        validate_content(text)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        output = OUTPUT_DIR / "第三章评分内容忠实摘要_真实回归_v2.docx"
        output.write_bytes(content)
        print(f"PASS existing={existing} chars={len(text)}")
        print(f"DOCX={output}")
        return
    if not SOURCE_PDF.exists():
        raise FileNotFoundError(f"找不到回归 PDF：{SOURCE_PDF}")
    headers = {"X-Api-Key": settings.docpilot_api_key} if settings.docpilot_api_key else {}
    with httpx.Client(base_url=BASE_URL, headers=headers, timeout=600, trust_env=False) as client:
        sid = unwrap(client.post("/sessions"), SessionResult).session_id
        target = unwrap(
            client.post(f"/sessions/{sid}/files/create", params={"name": "第三章评分内容忠实摘要.docx"}),
            FileResult,
        )
        with SOURCE_PDF.open("rb") as source:
            reference = unwrap(
                client.post(
                    f"/sessions/{sid}/assets/references",
                    files={"files": ("招标文件正文.pdf", source, "application/pdf")},
                ),
                list[AssetResult],
            )[0]
        instruction = (
            "把参考资料《招标文件正文.pdf》的第三章做忠实摘要，写入当前空白 Word。"
            "必须从第三章开头连续完整读取到第四章之前，完整覆盖形式评审、资格评审、"
            "响应性评审、商务评分全部细项、技术评分全部细项、投标报价及六随机五区间"
            "报价模型、评标方法和程序；不得使用第三章以外的内容，不得自拟事实。"
        )
        with client.stream(
            "POST",
            f"/sessions/{sid}/chat",
            json={"message": instruction, "asset_ids": [reference.asset_id]},
        ) as response:
            response.raise_for_status()
            planned = read_plan(response)
        validate_evidence(planned.plan, reference.asset_id)
        confirmed = unwrap(
            client.post(
                f"/sessions/{sid}/plans/{planned.plan_id}/confirm",
                json={"answers": {}, "async_mode": True, "execution_mode": "direct"},
            ),
            ConfirmResult,
        )
        if not confirmed.queued or not confirmed.job_id:
            raise RuntimeError("计划未进入后台执行队列")
        wait_for_job(client, sid, confirmed.job_id)
        files = unwrap(client.get(f"/sessions/{sid}/files"), list[FileResult])
        latest = next(item for item in files if item.file_id == target.file_id)
        download = client.get(
            f"/sessions/{sid}/files/{target.file_id}/download",
            params={"version": latest.current_version},
        )
        download.raise_for_status()
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        output = OUTPUT_DIR / f"{sid}_第三章忠实摘要_v{latest.current_version}.docx"
        output.write_bytes(download.content)
        text = document_text(download.content)
        validate_content(text)
        print(f"PASS sid={sid} file={target.file_id} version=v{latest.current_version}")
        print(f"DOCX={output}")


if __name__ == "__main__":
    main()
