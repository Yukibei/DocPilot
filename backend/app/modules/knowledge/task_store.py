"""知识库长任务的状态存储。

生成一次需要数分钟，任务状态原先只存在进程内存里，后端一重启就全部丢失，
用户无从查询已提交的任务结果，招标解析缓存也随之失效。

Redis 不可用时回退到进程内存：开发环境不该因为缺少中间件而阻塞，
但回退状态会打日志，避免线上误以为已经持久化。
"""
from __future__ import annotations

import logging
from typing import TypeVar

from pydantic import BaseModel
from redis.asyncio import Redis

from app.config import settings


LOGGER = logging.getLogger("docpilot.knowledge.task_store")

ModelT = TypeVar("ModelT", bound=BaseModel)

DEFAULT_TTL_SECONDS = 7 * 24 * 3600


class TaskStore:
    """按命名空间隔离的任务状态存储。"""

    def __init__(self, namespace: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> None:
        self._namespace = namespace
        self._ttl = ttl_seconds
        self._client: Redis | None = None
        self._fallback: dict[str, str] = {}
        self._degraded = False

    def _key(self, task_id: str) -> str:
        return f"docpilot:knowledge:{self._namespace}:{task_id}"

    async def _redis(self) -> Redis | None:
        if self._degraded:
            return None
        if self._client is None:
            self._client = Redis.from_url(settings.redis_url, decode_responses=True)
        try:
            await self._client.ping()
        except Exception:
            if not self._degraded:
                LOGGER.warning(
                    "Redis 不可用，任务状态回退到进程内存，重启后将丢失：%s",
                    self._namespace,
                )
            self._degraded = True
            return None
        return self._client

    async def save(self, task_id: str, payload: BaseModel) -> None:
        raw = payload.model_dump_json()
        client = await self._redis()
        if client is None:
            self._fallback[task_id] = raw
            return
        await client.set(self._key(task_id), raw, ex=self._ttl)

    async def load(self, task_id: str, model: type[ModelT]) -> ModelT | None:
        client = await self._redis()
        raw = (
            self._fallback.get(task_id)
            if client is None
            else await client.get(self._key(task_id))
        )
        if raw is None:
            return None
        return model.model_validate_json(raw)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
