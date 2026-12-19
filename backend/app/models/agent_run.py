"""编辑器 Agent Run 的持久化状态与事件模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.models.plan import EditPlan

RunStatus = Literal[
    "queued", "running", "waiting_confirmation", "completed", "failed", "cancelled"
]
RunEventType = Literal["status", "token", "plan", "final_text", "error", "done"]
ActivityStatus = Literal["running", "completed", "failed"]


class AgentRunEvent(BaseModel):
    seq: int = Field(ge=1)
    event: RunEventType
    stage: str = ""
    detail: str = ""
    activity_status: ActivityStatus = "completed"
    text: str = ""
    plan_id: str = ""
    plan: EditPlan | None = None
    assistant_text: str = ""
    message: str = ""
    ts: float


class AgentRun(BaseModel):
    run_id: str
    message: str
    asset_ids: list[str] = Field(default_factory=list)
    context_file_ids: list[str] | None = None
    status: RunStatus = "queued"
    assistant_text: str = ""
    plan_id: str = ""
    current_stage: str = "queued"
    current_detail: str = "任务已进入队列"
    error: str = ""
    cancel_requested: bool = False
    events: list[AgentRunEvent] = Field(default_factory=list)
    created_at: float
    updated_at: float

    @property
    def last_event_seq(self) -> int:
        return self.events[-1].seq if self.events else 0


class AgentRunBrief(BaseModel):
    run_id: str
    status: RunStatus
    message: str
    assistant_text: str = ""
    plan_id: str = ""
    current_stage: str = ""
    current_detail: str = ""
    error: str = ""
    last_event_seq: int = 0
    created_at: float
    updated_at: float


def run_brief(run: AgentRun) -> AgentRunBrief:
    return AgentRunBrief(
        run_id=run.run_id,
        status=run.status,
        message=run.message,
        assistant_text=run.assistant_text,
        plan_id=run.plan_id,
        current_stage=run.current_stage,
        current_detail=run.current_detail,
        error=run.error,
        last_event_seq=run.last_event_seq,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


__all__ = [
    "ActivityStatus", "AgentRun", "AgentRunBrief", "AgentRunEvent",
    "RunEventType", "RunStatus", "run_brief",
]
