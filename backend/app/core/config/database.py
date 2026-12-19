"""数据库配置；本模块不创建连接。"""
from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from app.core.config.application import SETTINGS_CONFIG


class DatabaseSettings(BaseSettings):
    """PostgreSQL 连接参数。"""

    model_config = SETTINGS_CONFIG

    database_url: str = Field(
        "postgresql+asyncpg://docpilot:docpilot@localhost:5432/docpilot",
        min_length=1,
        max_length=4096,
    )
    database_echo: bool = False
