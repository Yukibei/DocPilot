"""Redis 配置；本模块不创建连接。"""
from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from app.core.config.application import SETTINGS_CONFIG


class RedisSettings(BaseSettings):
    """Redis 连接参数。"""

    model_config = SETTINGS_CONFIG

    redis_url: str = Field("redis://localhost:6379/0", min_length=1, max_length=4096)
