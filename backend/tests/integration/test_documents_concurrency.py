"""文档上传提交前并发撤权测试。"""
from __future__ import annotations

import asyncio
import os
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.infrastructure.storage.port import ObjectStorage
from app.main import create_app
from tests.integration.test_documents_api import (
    EMAIL, IDEMPOTENCY_KEY, ORG, PASSWORD, SOURCE, SPACE, USER,
    _cleanup_database, _cleanup_objects, _setup_database,
    _s3_client,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)


@pytest.fixture
def client() -> Iterator[TestClient]:
    asyncio.run(_setup_database())
    _cleanup_objects()
    try:
        with TestClient(create_app()) as active:
            login = active.post(
                "/api/v2/auth/login", json={"username": EMAIL, "password": PASSWORD}
            )
            assert login.status_code == 200
            yield active
    finally:
        _cleanup_objects()
        asyncio.run(_cleanup_database())


def test_direct_membership_revoked_during_streaming_prevents_commit(
    client: TestClient,
) -> None:
    original: ObjectStorage = client.app.state.object_storage
    uploaded = threading.Event()
    resume = threading.Event()

    class PausingStorage:
        async def upload_file(self, key: str, path: Path, content_type: str) -> None:
            await original.upload_file(key, path, content_type)
            uploaded.set()
            await asyncio.to_thread(resume.wait)

        async def copy_object(self, source_key: str, target_key: str) -> None:
            await original.copy_object(source_key, target_key)

        async def delete_object(self, key: str) -> None:
            await original.delete_object(key)

        def iter_object(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
            return original.iter_object(key, chunk_size)

        async def close(self) -> None:
            return None

    client.app.state.object_storage = PausingStorage()

    def upload() -> int:
        response = client.post(
            f"/api/v2/spaces/{SPACE}/documents",
            headers={"Idempotency-Key": IDEMPOTENCY_KEY},
            files={
                "file": (
                    "source.docx", SOURCE.read_bytes(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"title": "并发撤权"},
        )
        return response.status_code

    async def revoke_and_count() -> int:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM space_memberships WHERE space_id=:space AND user_id=:user"),
                    {"space": SPACE, "user": USER},
                )
            async with engine.connect() as connection:
                value = await connection.scalar(
                    text("SELECT count(*) FROM documents WHERE space_id=:space"),
                    {"space": SPACE},
                )
                return int(value or 0)
        finally:
            await engine.dispose()

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(upload)
            assert uploaded.wait(timeout=10)
            assert asyncio.run(revoke_and_count()) == 0
            resume.set()
            assert future.result(timeout=15) == 404
    finally:
        resume.set()
        client.app.state.object_storage = original

    assert asyncio.run(revoke_and_count()) == 0


def test_same_idempotency_key_concurrently_returns_one_document(
    client: TestClient,
) -> None:
    barrier = threading.Barrier(2)

    def upload_once() -> tuple[int, dict[str, object]]:
        with TestClient(create_app()) as competing:
            login = competing.post(
                "/api/v2/auth/login", json={"username": EMAIL, "password": PASSWORD}
            )
            assert login.status_code == 200
            barrier.wait(timeout=10)
            response = competing.post(
                f"/api/v2/spaces/{SPACE}/documents",
                headers={"Idempotency-Key": "task8-concurrent-same-key"},
                files={
                    "file": (
                        "source.docx", SOURCE.read_bytes(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                data={"title": "并发幂等"},
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: upload_once(), range(2)))

    assert all(status in {200, 201} for status, _ in results)
    assert results[0][1]["document_id"] == results[1][1]["document_id"]
    assert results[0][1]["version_id"] == results[1][1]["version_id"]

    async def counts() -> tuple[int, int]:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.connect() as connection:
                documents = await connection.scalar(
                    text(
                        "SELECT count(*) FROM documents WHERE organization_id=:org "
                        "AND space_id=:space AND created_by_user_id=:user "
                        "AND idempotency_key='task8-concurrent-same-key'"
                    ),
                    {"org": ORG, "space": SPACE, "user": USER},
                )
                versions = await connection.scalar(
                    text(
                        "SELECT count(*) FROM document_versions dv JOIN documents d "
                        "ON d.id=dv.document_id WHERE d.idempotency_key='task8-concurrent-same-key'"
                    )
                )
                return int(documents or 0), int(versions or 0)
        finally:
            await engine.dispose()

    assert asyncio.run(counts()) == (1, 1)
    s3 = _s3_client()
    try:
        bucket = os.getenv("MINIO_BUCKET", "docpilot")
        final_count = s3.list_objects_v2(
            Bucket=bucket, Prefix=f"org/{ORG}/"
        ).get("KeyCount", 0)
        temporary_count = s3.list_objects_v2(
            Bucket=bucket, Prefix="tmp/documents/"
        ).get("KeyCount", 0)
    finally:
        s3.close()
    assert (final_count, temporary_count) == (1, 0)
