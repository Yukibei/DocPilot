"""PostgreSQL 异步健康探针。"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.infrastructure.timeout import require_positive_timeout


@dataclass(frozen=True, slots=True)
class DatabaseHealthProbe:
    """通过独立短连接执行只读查询。"""

    database_url: str = field(repr=False)
    timeout_seconds: float = 5.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "timeout_seconds",
            require_positive_timeout(self.timeout_seconds),
        )

    async def check(self) -> None:
        await asyncio.wait_for(self._check_once(), timeout=self.timeout_seconds)

    async def _check_once(self) -> None:
        engine = create_async_engine(self.database_url, pool_pre_ping=True)
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        finally:
            await engine.dispose()
