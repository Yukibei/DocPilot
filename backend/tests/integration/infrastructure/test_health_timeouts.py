from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable
from typing import Protocol

import pytest

from app.infrastructure.database.health import DatabaseHealthProbe
from app.infrastructure.health import InfrastructureHealthClient
from app.infrastructure.queue.health import RedisHealthProbe
from app.infrastructure.storage.health import StorageHealthProbe


class _HealthyProbe:
    async def check(self) -> None:
        return None


class _BlockingProbe:
    async def check(self) -> None:
        await asyncio.Event().wait()


class _Checkable(Protocol):
    async def check(self) -> None: ...


async def _block_forever(self: object) -> None:
    await asyncio.Event().wait()


def _assert_probe_times_out(probe: _Checkable) -> None:
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(probe.check())
    assert time.monotonic() - started < 0.5


def test_database_probe_enforces_total_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    probe = DatabaseHealthProbe("postgresql+asyncpg://unused", timeout_seconds=0.01)
    monkeypatch.setattr(DatabaseHealthProbe, "_check_once", _block_forever)

    _assert_probe_times_out(probe)


def test_redis_probe_enforces_total_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    probe = RedisHealthProbe("redis://unused", timeout_seconds=0.01)
    monkeypatch.setattr(RedisHealthProbe, "_check_once", _block_forever)

    _assert_probe_times_out(probe)


def test_storage_probe_enforces_total_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    probe = StorageHealthProbe(
        endpoint_url="http://unused",
        access_key="access",
        secret_key="secret",
        timeout_seconds=0.01,
        connect_timeout_seconds=0.001,
        read_timeout_seconds=0.001,
    )
    monkeypatch.setattr(StorageHealthProbe, "_check_once", _block_forever)

    _assert_probe_times_out(probe)


def test_aggregate_timeout_returns_down_without_exception_details() -> None:
    client = InfrastructureHealthClient(
        database=_BlockingProbe(),
        redis=_HealthyProbe(),
        storage=_HealthyProbe(),
        timeout_seconds=0.01,
    )

    started = time.monotonic()
    result = asyncio.run(client.check_all())

    assert time.monotonic() - started < 0.5
    assert result.database == "down"
    assert result.redis == "ok"
    assert result.storage == "ok"
    assert result.failures[0].error_type == "TimeoutError"
    assert "Event" not in repr(result)


@pytest.mark.parametrize("timeout", [0, -1, math.inf, math.nan])
def test_health_timeouts_must_be_finite_and_positive(timeout: float) -> None:
    builders: tuple[Callable[[float], object], ...] = (
        lambda value: InfrastructureHealthClient(
            database=_HealthyProbe(),
            redis=_HealthyProbe(),
            storage=_HealthyProbe(),
            timeout_seconds=value,
        ),
        lambda value: DatabaseHealthProbe(
            "postgresql+asyncpg://unused", timeout_seconds=value
        ),
        lambda value: RedisHealthProbe("redis://unused", timeout_seconds=value),
        lambda value: StorageHealthProbe(
            endpoint_url="http://unused",
            access_key="access",
            secret_key="secret",
            timeout_seconds=value,
        ),
    )

    for builder in builders:
        with pytest.raises(ValueError):
            builder(timeout)
