"""S3/MinIO 健康探针。"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol, cast

import boto3
from botocore.config import Config

from app.infrastructure.timeout import require_positive_timeout


class StorageClient(Protocol):
    """健康检查使用的最小 S3 客户端边界。"""

    def list_buckets(self) -> object: ...

    def close(self) -> None: ...


StorageClientFactory = Callable[[], StorageClient]


@dataclass(frozen=True, slots=True)
class StorageHealthProbe:
    """使用最小的列桶请求验证 S3 兼容端点。"""

    endpoint_url: str
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    region_name: str = "us-east-1"
    timeout_seconds: float = 5.0
    connect_timeout_seconds: float = 0.5
    read_timeout_seconds: float = 1.0
    total_max_attempts: int = 1
    client_factory: StorageClientFactory | None = field(
        default=None,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "timeout_seconds",
            require_positive_timeout(self.timeout_seconds),
        )
        object.__setattr__(
            self,
            "connect_timeout_seconds",
            require_positive_timeout(self.connect_timeout_seconds),
        )
        object.__setattr__(
            self,
            "read_timeout_seconds",
            require_positive_timeout(self.read_timeout_seconds),
        )
        if self.total_max_attempts != 1:
            raise ValueError("total_max_attempts 必须固定为 1")
        internal_budget = (
            self.connect_timeout_seconds + self.read_timeout_seconds
        ) * self.total_max_attempts
        if internal_budget >= self.timeout_seconds:
            raise ValueError("S3 内部网络超时预算必须短于外层总超时")

    async def check(self) -> None:
        await asyncio.wait_for(self._check_once(), timeout=self.timeout_seconds)

    async def _check_once(self) -> None:
        await asyncio.to_thread(self._check_sync)

    def _check_sync(self) -> None:
        client = self.client_factory() if self.client_factory else self._create_client()
        try:
            client.list_buckets()
        finally:
            client.close()

    def _create_client(self) -> StorageClient:
        return cast(
            StorageClient,
            boto3.client(
                "s3",
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                region_name=self.region_name,
                config=Config(
                    connect_timeout=self.connect_timeout_seconds,
                    read_timeout=self.read_timeout_seconds,
                    retries={
                        "total_max_attempts": self.total_max_attempts,
                        "mode": "standard",
                    },
                ),
            ),
        )
