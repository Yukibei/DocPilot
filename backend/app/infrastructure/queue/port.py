"""任务队列端口。"""
from __future__ import annotations

from typing import Protocol
from uuid import UUID


class TaskQueue(Protocol):
    async def publish(self, task_id: UUID) -> None: ...
    async def receive(self, timeout_seconds: int = 5) -> UUID | None: ...
    async def close(self) -> None: ...


__all__ = ["TaskQueue"]
