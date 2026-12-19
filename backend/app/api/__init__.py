"""HTTP API 聚合包。"""

from app.api.router import register_routes, v2_router

__all__ = ["register_routes", "v2_router"]
