"""兼容既有 API 注册入口。"""

from app.modules.tenders.routes import router

__all__ = ["router"]
