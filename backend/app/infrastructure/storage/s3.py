"""S3/MinIO 对象存储实现与生命周期。"""
from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from botocore.client import BaseClient
from fastapi import FastAPI

from app.infrastructure.storage.port import ObjectStorage


class S3ObjectStorage:
    def __init__(self, client: BaseClient, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    async def object_exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            await asyncio.to_thread(self._client.head_object, Bucket=self._bucket, Key=key)
            return True
        except ClientError as exc:
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status == 404:
                return False
            raise

    async def upload_file(self, key: str, path: Path, content_type: str) -> None:
        await asyncio.to_thread(
            self._client.upload_file,
            str(path), self._bucket, key,
            ExtraArgs={"ContentType": content_type},
        )

    async def copy_object(self, source_key: str, target_key: str) -> None:
        await asyncio.to_thread(
            self._client.copy_object,
            Bucket=self._bucket,
            CopySource={"Bucket": self._bucket, "Key": source_key},
            Key=target_key,
        )

    async def delete_object(self, key: str) -> None:
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)

    def iter_object(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        body = response["Body"]
        try:
            yield from body.iter_chunks(chunk_size=chunk_size)
        finally:
            body.close()

    async def close(self) -> None:
        await asyncio.to_thread(self._client.close)


async def startup_storage(app: FastAPI) -> None:
    from app.config import settings
    from app.infrastructure.storage.factory import create_object_storage

    app.state.object_storage = create_object_storage(settings)


async def shutdown_storage(app: FastAPI) -> None:
    storage: ObjectStorage = app.state.object_storage
    await storage.close()
    del app.state.object_storage


__all__ = ["S3ObjectStorage", "shutdown_storage", "startup_storage"]
