"""Redis 列表任务队列。"""
from __future__ import annotations

import os
from uuid import UUID

from redis.asyncio import Redis


class RedisTaskQueue:
    KEY = "docpilot:tasks"
    # blpop 的阻塞时长（秒）。socket 读超时必须大于它，否则 redis-py 8.x 会在
    # 服务端返回 nil 之前先抛 TimeoutError，导致空闲时每轮取任务都失败。
    BLOCK_SECONDS = 5
    SOCKET_TIMEOUT_SECONDS = BLOCK_SECONDS * 4

    def __init__(self, client: Redis, key: str | None = None) -> None:
        self._client = client
        self._key = key or os.getenv("TASK_QUEUE_KEY", self.KEY)

    @classmethod
    def from_url(cls, redis_url: str) -> "RedisTaskQueue":
        return cls(Redis.from_url(
            redis_url,
            decode_responses=True,
            protocol=2,
            socket_timeout=cls.SOCKET_TIMEOUT_SECONDS,
        ))

    async def publish(self, task_id: UUID) -> None:
        await self._client.rpush(self._key, str(task_id))

    async def receive(self, timeout_seconds: int | None = None) -> UUID | None:
        item = await self._client.blpop(
            self._key, timeout=timeout_seconds or self.BLOCK_SECONDS
        )
        return UUID(item[1]) if item else None

    async def close(self) -> None:
        await self._client.aclose()


__all__ = ["RedisTaskQueue"]
