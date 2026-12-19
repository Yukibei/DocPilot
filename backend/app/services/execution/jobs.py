"""后台执行计划任务。"""
from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field
from pydantic import ValidationError

from app.models.plan import AffectedFile, ExecutionMode, PlanRecord
from app.services import executor
from app.services.store import Session
from app.services.store import Store

JobStatus = Literal["queued", "running", "succeeded", "failed"]


class ExecutionJobMeta(BaseModel):
    job_id: str
    session_id: str
    plan_id: str
    status: JobStatus = "queued"
    execution_mode: ExecutionMode = "direct"
    created_at: float
    updated_at: float
    affected_files: list[AffectedFile] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str = ""
    skipped_note: str = ""


@dataclass
class ExecutionJob:
    job_id: str
    session_id: str
    plan_id: str
    status: JobStatus = "queued"
    execution_mode: ExecutionMode = "direct"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    affected_files: list[AffectedFile] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    skipped_note: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "job_id": self.job_id,
            "session_id": self.session_id,
            "plan_id": self.plan_id,
            "status": self.status,
            "execution_mode": self.execution_mode,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "affected_files": [a.model_dump() for a in self.affected_files],
            "warnings": self.warnings,
            "error": self.error,
            "skipped_note": self.skipped_note,
        }

    def to_meta(self) -> ExecutionJobMeta:
        return ExecutionJobMeta.model_validate(self.to_dict())

    @classmethod
    def from_meta(cls, value: ExecutionJobMeta) -> "ExecutionJob":
        return cls(
            job_id=value.job_id,
            session_id=value.session_id,
            plan_id=value.plan_id,
            status=value.status,
            execution_mode=value.execution_mode,
            created_at=value.created_at,
            updated_at=value.updated_at,
            affected_files=list(value.affected_files),
            warnings=list(value.warnings),
            error=value.error,
            skipped_note=value.skipped_note,
        )


class ExecutionJobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, ExecutionJob] = {}
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="docpilot-job")

    def submit(
        self,
        session: Session,
        record: PlanRecord,
        skipped_note: str = "",
        execution_mode: ExecutionMode = "direct",
    ) -> ExecutionJob:
        record.status = "running"
        session.persist()
        job = ExecutionJob(
            job_id=f"j_{uuid.uuid4().hex[:10]}",
            session_id=session.session_id,
            plan_id=record.plan_id,
            execution_mode=execution_mode,
            skipped_note=skipped_note,
        )
        self._jobs[job.job_id] = job
        self._persist(session, job)
        self._executor.submit(self._run, session, record, job, skipped_note, execution_mode)
        return job

    def get(self, job_id: str) -> ExecutionJob | None:
        return self._jobs.get(job_id)

    def initialize(self, store: Store) -> None:
        """恢复任务索引；中断的 running/queued 计划会使用原 job_id 继续执行。"""
        if self._jobs:
            return
        for brief in store.list_sessions():
            session = store.get(brief.session_id)
            if session is None:
                continue
            job_dir = session.root / "jobs"
            if not job_dir.exists():
                continue
            for path in job_dir.glob("*.json"):
                try:
                    meta = ExecutionJobMeta.model_validate_json(path.read_text(encoding="utf-8"))
                    job = ExecutionJob.from_meta(meta)
                except (OSError, ValidationError):
                    continue
                self._jobs[job.job_id] = job
                record = session.plans.get(job.plan_id)
                if record is None or job.status in ("succeeded", "failed"):
                    continue
                if record.status == "executed":
                    job.status = "succeeded"
                    job.affected_files = list(record.affected_files)
                    self._persist(session, job)
                elif record.status == "failed":
                    job.status = "failed"
                    job.error = record.error or "任务在上次运行时失败"
                    self._persist(session, job)
                else:
                    record.status = "running"
                    session.add_activity("execution_recovered", "已恢复中断的文档任务", record.plan.summary, "running")
                    self._executor.submit(
                        self._run, session, record, job, job.skipped_note, job.execution_mode
                    )

    def _run(
        self,
        session: Session,
        record: PlanRecord,
        job: ExecutionJob,
        skipped_note: str,
        execution_mode: ExecutionMode,
    ) -> None:
        job.status = "running"
        job.updated_at = time.time()
        self._persist(session, job)
        session.add_activity("execution_running", "正在执行文档修改", record.plan.summary, "running")
        try:
            with session.lock:
                result = executor.execute_plan(session, record, execution_mode)
            job.affected_files = result.affected_files
            job.warnings = result.warnings
            job.status = "succeeded"

            note = "；".join(
                f"{session.files[a.file_id].name} → v{a.new_version}"
                for a in result.affected_files
            )
            warn = ("\n注意：" + "；".join(result.warnings)) if result.warnings else ""
            session.add_message(
                "assistant",
                f"✅ 已执行：{record.plan.summary}\n生成新版本：{note}{warn}{skipped_note}",
                plan_id=record.plan_id,
            )
            session.add_activity("execution_completed", "后台修改任务已完成", note)
        except executor.ExecuteError as exc:
            record.error = str(exc)
            record.status = "failed"
            job.error = str(exc)
            job.status = "failed"
            session.add_message(
                "assistant",
                f"[执行失败] {exc}（文档未被修改，已保持原版本）",
                plan_id=record.plan_id,
            )
            session.add_activity("execution_failed", "后台修改任务失败", str(exc), "failed")
        except Exception as exc:  # 防御：后台线程异常也要落到 job 状态
            record.error = str(exc)
            record.status = "failed"
            job.error = str(exc)
            job.status = "failed"
            session.add_activity("execution_failed", "后台修改任务异常", str(exc), "failed")
        finally:
            job.updated_at = time.time()
            self._persist(session, job)

    @staticmethod
    def _persist(session: Session, job: ExecutionJob) -> None:
        job_dir = session.root / "jobs"
        job_dir.mkdir(parents=True, exist_ok=True)
        path = job_dir / f"{job.job_id}.json"
        temporary = job_dir / f"{job.job_id}.{uuid.uuid4().hex}.tmp"
        temporary.write_text(job.to_meta().model_dump_json(), encoding="utf-8")
        temporary.replace(path)


execution_jobs = ExecutionJobStore()
