from __future__ import annotations

import asyncio
import threading
import time

import pytest
from botocore.config import Config

from app.infrastructure.storage.health import StorageHealthProbe


class _FakeStorageClient:
    def __init__(self, *, should_fail: bool) -> None:
        self.should_fail = should_fail
        self.closed = False

    def list_buckets(self) -> None:
        if self.should_fail:
            raise RuntimeError("secret-storage-detail")

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize("should_fail", [False, True])
def test_storage_client_is_closed_after_every_check(should_fail: bool) -> None:
    client = _FakeStorageClient(should_fail=should_fail)
    probe = StorageHealthProbe(
        endpoint_url="http://unused",
        access_key="access",
        secret_key="secret",
        timeout_seconds=0.2,
        connect_timeout_seconds=0.01,
        read_timeout_seconds=0.01,
        client_factory=lambda: client,
    )

    if should_fail:
        with pytest.raises(RuntimeError, match="secret-storage-detail"):
            asyncio.run(probe.check())
    else:
        asyncio.run(probe.check())

    assert client.closed is True


def test_storage_probe_builds_bounded_botocore_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeStorageClient(should_fail=False)
    captured_config: Config | None = None

    def build_client(
        service_name: str,
        *,
        endpoint_url: str,
        aws_access_key_id: str,
        aws_secret_access_key: str,
        region_name: str,
        config: Config,
    ) -> _FakeStorageClient:
        nonlocal captured_config
        assert service_name == "s3"
        captured_config = config
        return client

    monkeypatch.setattr("app.infrastructure.storage.health.boto3.client", build_client)
    probe = StorageHealthProbe(
        endpoint_url="http://unused",
        access_key="access",
        secret_key="secret",
        timeout_seconds=2.0,
        connect_timeout_seconds=0.2,
        read_timeout_seconds=0.4,
        total_max_attempts=1,
    )

    asyncio.run(probe.check())

    assert captured_config is not None
    assert captured_config.connect_timeout == 0.2
    assert captured_config.read_timeout == 0.4
    assert captured_config.retries["total_max_attempts"] == 1
    assert captured_config.retries["mode"] == "standard"
    assert client.closed is True


def test_storage_timeout_waits_for_worker_cleanup() -> None:
    entered = threading.Event()
    release = threading.Event()

    class _BlockingStorageClient(_FakeStorageClient):
        def list_buckets(self) -> None:
            entered.set()
            release.wait(timeout=1.0)

    client = _BlockingStorageClient(should_fail=False)
    probe = StorageHealthProbe(
        endpoint_url="http://unused",
        access_key="access",
        secret_key="secret",
        timeout_seconds=0.02,
        connect_timeout_seconds=0.005,
        read_timeout_seconds=0.005,
        total_max_attempts=1,
        client_factory=lambda: client,
    )
    timer = threading.Timer(0.1, release.set)
    timer.start()
    started = time.monotonic()

    with pytest.raises(TimeoutError):
        asyncio.run(probe.check())

    timer.join(timeout=1.0)
    assert entered.is_set()
    assert client.closed is True
    assert 0.08 <= time.monotonic() - started < 0.5


@pytest.mark.parametrize(
    ("outer", "connect", "read", "attempts"),
    [
        (1.0, 0.6, 0.5, 1),
        (1.0, 0.2, 0.2, 2),
    ],
)
def test_storage_network_budget_must_fit_outer_timeout(
    outer: float,
    connect: float,
    read: float,
    attempts: int,
) -> None:
    with pytest.raises(ValueError):
        StorageHealthProbe(
            endpoint_url="http://unused",
            access_key="access",
            secret_key="secret",
            timeout_seconds=outer,
            connect_timeout_seconds=connect,
            read_timeout_seconds=read,
            total_max_attempts=attempts,
        )
