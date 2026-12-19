"""招标处理路由组合根。"""
from fastapi import APIRouter

from app.modules.tenders.routes import activity, artifacts, preview, projects, reviews

PREFIX = "/spaces/{space_id}/tenders"

router = APIRouter(tags=["tenders"])
router.include_router(projects.router, prefix=PREFIX)
router.include_router(reviews.router, prefix=PREFIX)
router.include_router(artifacts.router, prefix=PREFIX)
router.include_router(preview.router, prefix=PREFIX)
router.include_router(activity.router, prefix=PREFIX)

__all__ = ["router"]
