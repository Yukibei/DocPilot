"""旧配置模块兼容出口；新代码应从 ``app.core.config`` 导入。"""
from __future__ import annotations

from app.core.config import BACKEND_DIR, Settings, settings

BASE_DIR = BACKEND_DIR

__all__ = ["BASE_DIR", "Settings", "settings"]
