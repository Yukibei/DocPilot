"""新旧 API 的集中注册入口。"""
from __future__ import annotations

from fastapi import APIRouter, FastAPI

from app.config import settings
from app.modules.identity import router as identity_router
from app.modules.approvals import router as approvals_router
from app.modules.dashboard import router as dashboard_router
from app.modules.documents import router as documents_router
from app.modules.knowledge import router as knowledge_router
from app.modules.organizations import router as organizations_router
from app.modules.spaces import router as spaces_router
from app.modules.tasks import router as tasks_router
from app.modules.tenders import router as tenders_router
from app.routers import assets, chat, files, jobs, plans, runs, sessions

v2_router = APIRouter(prefix="/api/v2", tags=["system"])
legacy_system_router = APIRouter(prefix="/api", tags=["system"])


@v2_router.get("/health")
def v2_health() -> dict[str, str]:
    return {"status": "ok"}


@legacy_system_router.get("/health")
def legacy_health() -> dict[str, object]:
    return {
        "code": 0,
        "msg": "ok",
        "data": {
            "soffice": bool(settings.soffice),
            "llm_configured": bool(settings.openai_api_key),
            "model": settings.openai_model,
            "plan_model": settings.plan_model,
            "polish_model": settings.polish_model,
            "fast_model": settings.fast_model,
            "llm_max_retries": settings.llm_max_retries,
        },
    }


def register_routes(app: FastAPI) -> None:
    """按稳定顺序注册企业 API 与全部旧编辑器路由。"""
    app.include_router(v2_router)
    app.include_router(identity_router, prefix="/api/v2")
    app.include_router(documents_router.router, prefix="/api/v2")
    app.include_router(knowledge_router.router, prefix="/api/v2")
    app.include_router(organizations_router.router, prefix="/api/v2")
    app.include_router(spaces_router.router, prefix="/api/v2")
    app.include_router(tasks_router.router, prefix="/api/v2")
    app.include_router(tenders_router.router, prefix="/api/v2")
    app.include_router(approvals_router.router, prefix="/api/v2")
    app.include_router(dashboard_router.router, prefix="/api/v2")
    app.include_router(legacy_system_router)
    app.include_router(sessions.router)
    app.include_router(files.router)
    app.include_router(files.template_router)
    app.include_router(assets.router)
    app.include_router(chat.router)
    app.include_router(plans.router)
    app.include_router(jobs.router)
    app.include_router(runs.router)


__all__ = ["register_routes", "v2_router"]
