"""后台任务查询路由。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.api import fail, ok, require_api_key
from app.services.execution.jobs import execution_jobs
from app.services.store import store

router = APIRouter(prefix="/api/sessions/{sid}/jobs", tags=["jobs"], dependencies=[Depends(require_api_key)])


@router.get("/{job_id}")
def get_job(sid: str, job_id: str):
    if not store.get(sid):
        raise fail(4001, "会话不存在", 404)
    job = execution_jobs.get(job_id)
    if not job or job.session_id != sid:
        raise fail(4001, "任务不存在", 404)
    return ok(job.to_dict())
