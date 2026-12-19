"""会话存储层的元数据模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.models.agent_run import AgentRun
from app.models.plan import PlanRecord


class VersionMeta(BaseModel):
    version: int
    note: str
    ts: float


class FileMeta(BaseModel):
    file_id: str
    name: str
    current_version: int = 1
    versions: list[VersionMeta] = Field(default_factory=list)


class AssetMeta(BaseModel):
    asset_id: str
    kind: Literal["image", "reference"] = "image"
    name: str
    content_type: str
    size: int
    extension: str
    extracted_text: str = ""
    text_chars: int = 0
    source_complete: bool = True
    page_count: int | None = None
    missing_text_pages: list[int] = Field(default_factory=list)


class ExecutionStepMeta(BaseModel):
    id: str
    stage: str
    title: str
    detail: str = ""
    status: Literal["running", "completed", "failed"] = "completed"
    ts: float


class MessageMeta(BaseModel):
    message_id: str
    role: Literal["user", "assistant"]
    content: str
    plan_id: str | None = None
    execution_steps: list[ExecutionStepMeta] = Field(default_factory=list)
    ts: float


class ActivityMeta(BaseModel):
    activity_id: str
    stage: str
    title: str
    detail: str = ""
    status: Literal["running", "completed", "failed"] = "completed"
    ts: float


class SessionMeta(BaseModel):
    session_id: str
    updated_at: float = 0.0
    files: list[FileMeta] = Field(default_factory=list)
    assets: list[AssetMeta] = Field(default_factory=list)
    messages: list[MessageMeta] = Field(default_factory=list)
    activities: list[ActivityMeta] = Field(default_factory=list)
    plans: list[PlanRecord] = Field(default_factory=list)
    runs: list[AgentRun] = Field(default_factory=list)


class FileBrief(BaseModel):
    file_id: str
    name: str
    size_bytes: int
    current_version: int
    versions: list[VersionMeta]


class AssetBrief(BaseModel):
    asset_id: str
    kind: Literal["image", "reference"]
    name: str
    content_type: str
    size: int
    text_chars: int = 0
    source_complete: bool = True
    page_count: int | None = None
    missing_text_pages: list[int] = Field(default_factory=list)


class ActivityBrief(BaseModel):
    activity_id: str
    stage: str
    title: str
    detail: str
    status: Literal["running", "completed", "failed"]
    ts: float


class PlanBrief(BaseModel):
    status: Literal["draft", "running", "executed", "rejected", "failed"]
    summary: str


class SessionBrief(BaseModel):
    session_id: str
    updated_at: float = 0.0
    files: list[FileBrief]
    assets: list[AssetBrief] = Field(default_factory=list)
    activity_count: int = 0
    message_count: int
    plans: dict[str, PlanBrief]
