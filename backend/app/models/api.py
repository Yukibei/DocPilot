"""API 请求/响应模型与公共依赖。"""
from __future__ import annotations

from fastapi import Header, HTTPException
from pydantic import BaseModel, Field, JsonValue
from typing import Literal

from app.config import settings
from app.models.plan import ExecutionMode


def ok(data: object | None = None) -> dict[str, object | None]:
    return {"code": 0, "msg": "ok", "data": data}


def fail(code: int, msg: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "msg": msg})


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if settings.docpilot_api_key and x_api_key != settings.docpilot_api_key:
        raise HTTPException(status_code=401, detail={"code": 401, "msg": "无效的 X-Api-Key"})


class ChatRequest(BaseModel):
    message: str
    context_file_ids: list[str] | None = None
    asset_ids: list[str] = Field(default_factory=list)


class ConfirmRequest(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)
    selected_ops: list[int] | None = Field(
        default=None,
        description="仅执行计划中这些下标的操作（0 起）；None/全选执行全部。走缺参精化分支时忽略。",
    )
    async_mode: bool = Field(default=False, description="true 时后台执行并返回 job_id")
    execution_mode: ExecutionMode = Field(
        default="direct",
        description="direct 直接修改；tracked 生成 Word Track Changes（当前支持文本类操作）",
    )


class RollbackRequest(BaseModel):
    to_version: int


class PlanStepRollbackRequest(BaseModel):
    before_op_index: int = Field(
        ge=0,
        description="回滚到该操作下标执行前；0 表示回到计划第 1 个操作执行前",
    )


TemplateEngine = Literal["auto", "docxtpl", "mailmerge", "mixed"]
DetectedTemplateEngine = Literal["docxtpl", "mailmerge", "mixed", "plain"]
TemplateFieldSource = Literal["jinja", "mailmerge"]


class TemplateField(BaseModel):
    name: str
    source: TemplateFieldSource


class TemplateDetectRequest(BaseModel):
    file_id: str
    version: int | None = None


class TemplateDetectResult(BaseModel):
    file_id: str
    version: int
    engine: DetectedTemplateEngine
    fields: list[TemplateField]


class TemplateFillRequest(BaseModel):
    template_file_id: str
    data: dict[str, JsonValue] = Field(default_factory=dict)
    output_name: str | None = None
    engine: TemplateEngine = "auto"
    version: int | None = None


class TemplateBatchItem(BaseModel):
    data: dict[str, JsonValue] = Field(default_factory=dict)
    output_name: str | None = None


class TemplateBatchRequest(BaseModel):
    template_file_id: str
    rows: list[TemplateBatchItem] = Field(min_length=1, max_length=200)
    output_name: str | None = None
    engine: TemplateEngine = "auto"
    version: int | None = None
