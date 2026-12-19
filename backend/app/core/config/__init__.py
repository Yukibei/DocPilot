"""分层配置聚合出口。"""
from __future__ import annotations

from app.core.config.application import ApplicationSettings, BACKEND_DIR
from app.core.config.database import DatabaseSettings
from app.core.config.redis import RedisSettings
from app.core.config.security import SecuritySettings
from app.core.config.storage import StorageSettings


class Settings(
    ApplicationSettings,
    DatabaseSettings,
    RedisSettings,
    SecuritySettings,
    StorageSettings,
):
    """兼容旧调用方式的扁平配置聚合器。"""


settings = Settings()

__all__ = [
    "ApplicationSettings",
    "BACKEND_DIR",
    "DatabaseSettings",
    "RedisSettings",
    "SecuritySettings",
    "Settings",
    "StorageSettings",
    "settings",
]
