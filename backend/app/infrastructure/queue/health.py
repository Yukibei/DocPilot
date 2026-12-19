"""Redis 异步健康探针。"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from redis.asyncio import Redis

from app.infrastructure.timeout import require_positive_timeout


@dataclass(frozen=True, slots=True)
class RedisHealthProbe:
    """创建短生命周期客户端并执行 PING。"""

    redis_url: str = field(repr=False)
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
        client = Redis.from_url(self.redis_url, decode_responses=True)
        try:
            if not await client.ping():
                raise ConnectionError("Redis PING 未返回成功")
        finally:
            await client.aclose()
