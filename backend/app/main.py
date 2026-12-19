"""DocPilot FastAPI 应用工厂与兼容入口。"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import register_routes
from app.config import settings
from app.core.lifespan import LifespanHooks, build_lifespan
from app.infrastructure.database.session import shutdown_database, startup_database
from app.infrastructure.storage.s3 import shutdown_storage, startup_storage
from app.modules.tenders.preview import TenderPreviewService

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(*, lifespan_hooks: LifespanHooks | None = None) -> FastAPI:
    """创建一个路由与生命周期相互隔离的 FastAPI 实例。"""
    custom_hooks = lifespan_hooks or LifespanHooks()
    application_hooks = LifespanHooks(
        startup=(startup_database, startup_storage, *custom_hooks.startup),
        shutdown=(shutdown_database, shutdown_storage, *custom_hooks.shutdown),
    )
    application = FastAPI(
        title=settings.app_title,
        version=settings.app_version,
        description=settings.app_description,
        lifespan=build_lifespan(application_hooks),
    )
    application.state.tender_preview_service = TenderPreviewService(
        max_bytes=settings.tender_pdf_max_bytes
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=settings.allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_routes(application)
    if FRONTEND_DIST.exists():
        application.mount(
            "/",
            StaticFiles(directory=str(FRONTEND_DIST), html=True),
            name="frontend",
        )
    return application


app = create_app()

__all__ = ["app", "create_app"]
