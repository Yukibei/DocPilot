"""按配置创建对象存储实现。"""
from __future__ import annotations

from typing import cast

import boto3
from botocore.client import BaseClient

from app.core.config.storage import StorageSettings
from app.infrastructure.storage.filesystem import FilesystemObjectStorage
from app.infrastructure.storage.port import ObjectStorage
from app.infrastructure.storage.s3 import S3ObjectStorage


def create_object_storage(settings: StorageSettings) -> ObjectStorage:
    if settings.storage_backend == "filesystem":
        return FilesystemObjectStorage(settings.workspace / "object-storage")
    client = cast(
        BaseClient,
        boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint_url,
            aws_access_key_id=settings.minio_root_user,
            aws_secret_access_key=settings.minio_root_password,
            region_name="us-east-1",
        ),
    )
    return S3ObjectStorage(client, settings.storage_bucket)


__all__ = ["create_object_storage"]
