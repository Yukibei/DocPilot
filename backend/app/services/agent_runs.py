"""可恢复的编辑器 Agent Run 后台执行器。"""
from __future__ import annotations

import threading
import time
import uuid
import logging
from concurrent.futures import ThreadPoolExecutor

from app.models.agent_run import AgentRun, AgentRunEvent
from app.models.api import ChatRequest
from app.models.plan import EditPlan
from app.modules.knowledge.contracts import ProgressEvent
from app.services import planner
from app.services.agent_run_steps import execution_steps, stage_title
from app.services.agent_workflows import detect_workflow, execute_workflow
from app.services.llm import MODEL_SERVICE_UNAVAILABLE
from app.services.planning.fast_paths import fast_image_doc_end_plan
from app.services.store import Session, Store

_TERMINAL = frozenset({"waiting_confirmation", "completed", "failed", "cancelled"})
_LOG = logging.getLogger(__name__)


class AgentRunManager:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="docpilot-run")
        self._active: set[str] = set()
        self._lock = threading.Lock()

    def initialize(self, store: Store) -> None:
        for brief in store.list_sessions():
            session = store.get(brief.session_id)
            if session is None:
                continue
            for run in session.runs.values():
                if run.status not in ("queued", "running"):
                    continue
                if run.plan_id:
                    run.status = "waiting_confirmation"
                    session.persist()
                    continue
                run.assistant_text = ""
                run.current_stage = "recovering"
                run.current_detail = "服务恢复后正在重新建立规划上下文"
                self._schedule(session, run)

    def submit(self, session: Session, request: ChatRequest) -> AgentRun:
        now = time.time()
        run = AgentRun(
            run_id=f"r_{uuid.uuid4().hex[:12]}",
            message=request.message,
            asset_ids=list(request.asset_ids),
            context_file_ids=request.context_file_ids,
            created_at=now,
            updated_at=now,
        )
        session.runs[run.run_id] = run
        session.add_message("user", request.message)
        self._event(
            session, run, "status", stage="queued", detail="任务已进入后台队列",
            activity_status="running",
        )
        self._schedule(session, run)
        return run

    def cancel(self, session: Session, run: AgentRun) -> AgentRun:
        if run.status in _TERMINAL:
            return run
        run.cancel_requested = True
        run.status = "cancelled"
        run.current_stage = "cancelled"
        run.current_detail = "用户已取消任务"
        self._event(
            session, run, "status", stage="cancelled", detail="用户已取消任务",
            activity_status="failed",
        )
        self._event(session, run, "done")
        return run

    def _schedule(self, session: Session, run: AgentRun) -> None:
        with self._lock:
            if run.run_id in self._active:
                return
            self._active.add(run.run_id)
        self._executor.submit(self._run, session, run)

    def _run(self, session: Session, run: AgentRun) -> None:
        try:
            if run.cancel_requested:
                return
            run.status = "running"
            run.current_stage = "llm_request"
            run.current_detail = "正在结合文档、参考资料和对话上下文分析要求"
            self._event(
                session, run, "status", stage=run.current_stage,
                detail=run.current_detail, activity_status="running",
            )
            workflow = detect_workflow(run.message)
            if workflow is not None:
                try:
                    result = execute_workflow(
                        session=session,
                        kind=workflow,
                        instruction=run.message,
                        context_file_ids=run.context_file_ids,
                        asset_ids=run.asset_ids,
                        on_progress=lambda event: self._workflow_progress(session, run, event),
                    )
                except Exception as error:
                    _LOG.exception("编辑器跨模块工作流失败 kind=%s sid=%s", workflow, session.session_id)
                    self._fail(session, run, str(error) or "文档工作流执行失败")
                    return
                self._complete_workflow(session, run, result.message)
                return
            planner_message = _planner_message(session, run.message, run.asset_ids)
            fast = fast_image_doc_end_plan(
                session,
                ChatRequest(
                    message=run.message,
                    asset_ids=run.asset_ids,
                    context_file_ids=run.context_file_ids,
                ),
            )
            if fast is not None:
                session.add_plan(fast)
                self._handle_plan(session, run, fast.plan_id, fast.plan, fast.plan.summary)
                return
            for raw_event in planner.run_planner(
                session, planner_message, run.context_file_ids
            ):
                if run.cancel_requested:
                    return
                self._handle_planner_event(session, run, raw_event)
                if run.status in _TERMINAL:
                    return
            if run.status == "running":
                self._fail(session, run, "模型响应结束，但没有产生可执行结果")
        except Exception:
            self._fail(session, run, MODEL_SERVICE_UNAVAILABLE)
        finally:
            with self._lock:
                self._active.discard(run.run_id)

    def _handle_planner_event(
        self, session: Session, run: AgentRun, raw_event: dict[str, object]
    ) -> None:
        name = str(raw_event.get("event", ""))
        data = raw_event.get("data")
        payload = data if isinstance(data, dict) else {}
        if name == "token":
            text = str(payload.get("text", ""))
            if text:
                run.assistant_text += text
                self._event(session, run, "token", text=text)
        elif name == "status":
            stage = str(payload.get("stage", "working"))
            detail = str(payload.get("detail", "正在处理文档任务"))
            status = str(payload.get("status", "completed"))
            activity_status = status if status in ("running", "completed", "failed") else "completed"
            run.current_stage, run.current_detail = stage, detail
            self._event(
                session, run, "status", stage=stage, detail=detail,
                activity_status=activity_status,
            )
            session.add_activity(
                stage, stage_title(stage, "正在处理文档任务"), detail,
                activity_status,
            )
        elif name == "plan":
            plan_value = payload.get("plan")
            plan = EditPlan.model_validate(plan_value)
            self._handle_plan(
                session, run, str(payload.get("plan_id", "")), plan,
                str(payload.get("assistant_text", "")) or run.assistant_text,
            )
        elif name == "final_text":
            text = str(payload.get("text", "")) or run.assistant_text
            run.assistant_text = text
            run.status = "completed"
            if text:
                session.add_message("assistant", text, execution_steps=execution_steps(run))
            self._event(session, run, "final_text", text=text)
            self._event(session, run, "done")
        elif name == "error":
            self._fail(session, run, str(payload.get("message", MODEL_SERVICE_UNAVAILABLE)))

    def _workflow_progress(self, session: Session, run: AgentRun, event: ProgressEvent) -> None:
        if run.cancel_requested:
            raise RuntimeError("任务已取消")
        run.current_stage = event.stage
        run.current_detail = event.detail
        self._event(
            session, run, "status", stage=event.stage, detail=event.detail,
            activity_status="running" if event.percent < 100 else "completed",
        )
        session.add_activity(
            event.stage,
            stage_title(event.stage, "正在执行文档工作流"),
            event.detail,
            "running" if event.percent < 100 else "completed",
        )

    def _complete_workflow(self, session: Session, run: AgentRun, message: str) -> None:
        run.assistant_text = message
        run.status = "completed"
        run.current_stage = "execution_completed"
        run.current_detail = message
        session.add_message("assistant", message, execution_steps=execution_steps(run))
        session.add_activity("execution_completed", "文档工作流已完成", message)
        self._event(session, run, "final_text", text=message)
        self._event(session, run, "done")

    def _handle_plan(
        self, session: Session, run: AgentRun, plan_id: str,
        plan: EditPlan, assistant_text: str,
    ) -> None:
        run.plan_id = plan_id
        run.assistant_text = assistant_text or plan.summary
        run.status = "waiting_confirmation"
        run.current_stage = "plan_ready"
        run.current_detail = plan.summary
        session.add_message(
            "assistant", run.assistant_text, plan_id=plan_id,
            execution_steps=execution_steps(run),
        )
        session.add_activity("plan_ready", "修改计划已生成", plan.summary)
        self._event(
            session, run, "plan", plan_id=plan_id, plan=plan,
            assistant_text=run.assistant_text,
        )
        self._event(session, run, "done")

    def _fail(self, session: Session, run: AgentRun, message: str) -> None:
        run.status = "failed"
        run.error = message
        run.current_stage = "failed"
        run.current_detail = message
        session.add_message("assistant", f"[错误] {message}", execution_steps=execution_steps(run))
        session.add_activity("failed", "文档处理遇到问题", message, "failed")
        self._event(session, run, "error", message=message, activity_status="failed")
        self._event(session, run, "done")

    @staticmethod
    def _event(
        session: Session,
        run: AgentRun,
        event: str,
        *,
        stage: str = "",
        detail: str = "",
        activity_status: str = "completed",
        text: str = "",
        plan_id: str = "",
        plan: EditPlan | None = None,
        assistant_text: str = "",
        message: str = "",
    ) -> None:
        now = time.time()
        run.events.append(AgentRunEvent(
            seq=run.last_event_seq + 1,
            event=event,
            stage=stage,
            detail=detail,
            activity_status=activity_status,
            text=text,
            plan_id=plan_id,
            plan=plan,
            assistant_text=assistant_text,
            message=message,
            ts=now,
        ))
        run.events = run.events[-1200:]
        run.updated_at = now
        session.persist()


def _planner_message(session: Session, message: str, asset_ids: list[str]) -> str:
    if not asset_ids:
        return message
    lines: list[str] = []
    for asset_id in asset_ids:
        asset = session.assets.get(asset_id)
        if asset is None:
            raise ValueError(f"附件不存在: {asset_id}")
        label = "图片" if asset.kind == "image" else "参考资料"
        lines.append(f"- [{label}] {asset.name}: asset_id={asset.asset_id}")
    return f"{message}\n\n【本轮上传附件】\n" + "\n".join(lines)


agent_runs = AgentRunManager()

__all__ = ["AgentRunManager", "agent_runs"]
