"""基础设施健康状态的强类型聚合。"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal, Protocol

from app.infrastructure.timeout import require_positive_timeout

HealthStatus = Literal["ok", "down", "error"]
ComponentName = Literal["database", "redis", "storage"]


class HealthProbe(Protocol):
    """所有异步健康探针必须遵循的最小契约。"""

    async def check(self) -> None:
        """健康时正常返回，不健康时抛出异常。"""


@dataclass(frozen=True, slots=True)
class HealthFailure:
    """不包含连接字符串或异常正文的安全失败信息。"""

    component: ComponentName
    error_type: str


@dataclass(frozen=True, slots=True)
class InfrastructureHealthResult:
    """三个基础设施组件的聚合结果。"""

    database: HealthStatus
    redis: HealthStatus
    storage: HealthStatus
    failures: tuple[HealthFailure, ...] = ()

    @property
    def is_healthy(self) -> bool:
        return not self.failures


class InfrastructureHealthClient:
    """并发执行三个探针并返回稳定、可序列化的状态。"""

    def __init__(
        self,
        *,
        database: HealthProbe,
        redis: HealthProbe,
        storage: HealthProbe,
        timeout_seconds: float = 5.0,
    ) -> None:
        self._database = database
        self._redis = redis
        self._storage = storage
        self._timeout_seconds = require_positive_timeout(timeout_seconds)

    async def check_all(self) -> InfrastructureHealthResult:
        checks = await asyncio.gather(
            self._run("database", self._database),
            self._run("redis", self._redis),
            self._run("storage", self._storage),
        )
        failures = tuple(
            failure for _name, _status, failure in checks if failure is not None
        )
        return InfrastructureHealthResult(
            database=checks[0][1],
            redis=checks[1][1],
            storage=checks[2][1],
            failures=failures,
        )

    async def _run(
        self,
        name: ComponentName,
        probe: HealthProbe,
    ) -> tuple[ComponentName, HealthStatus, HealthFailure | None]:
        try:
            await asyncio.wait_for(probe.check(), timeout=self._timeout_seconds)
        except TimeoutError:
            return name, "down", HealthFailure(name, "TimeoutError")
        except Exception as error:  # 健康聚合必须把单点异常转成状态
            return name, "error", HealthFailure(name, type(error).__name__)
        return name, "ok", None
