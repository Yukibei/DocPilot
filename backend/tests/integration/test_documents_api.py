"""文档上传下载的真实 PostgreSQL 与 MinIO 集成测试。"""
from __future__ import annotations

import asyncio
import hashlib
import os
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID

import boto3
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import create_app
from app.infrastructure.storage.port import ObjectStorage

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "backend/tests/_cache_sample.docx"
ORG = UUID("00000000-0000-0000-0000-000000000801")
USER = UUID("00000000-0000-0000-0000-000000000802")
SPACE = UUID("00000000-0000-0000-0000-000000000803")
FOREIGN_SPACE = UUID("00000000-0000-0000-0000-000000000804")
EMAIL = "documents@example.test"
PASSWORD = "Task8-Integration-Only!"
IDEMPOTENCY_KEY = "task8-upload-0001"


def _s3_client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["STORAGE_ENDPOINT_URL"],
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
        region_name="us-east-1",
    )


async def _setup_database() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    password_hash = PasswordHasher().hash(PASSWORD)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
            await connection.execute(
                text("INSERT INTO organizations(id,name,slug) VALUES (:id,'文档测试组织','task8-documents')"),
                {"id": ORG},
            )
            await connection.execute(
                text(
                    "INSERT INTO users(id,organization_id,email,display_name,status,password_hash) "
                    "VALUES (:id,:org,:email,'文档测试用户','active',:hash)"
                ),
                {"id": USER, "org": ORG, "email": EMAIL, "hash": password_hash},
            )
            await connection.execute(
                text(
                    "INSERT INTO spaces(id,organization_id,name,kind) VALUES "
                    "(:space,:org,'授权空间','project'),(:foreign,:org,'未授权空间','project')"
                ),
                {"space": SPACE, "foreign": FOREIGN_SPACE, "org": ORG},
            )
            await connection.execute(
                text(
                    "INSERT INTO space_memberships(space_id,user_id,access_level) "
                    "VALUES (:space,:user,'editor')"
                ),
                {"space": SPACE, "user": USER},
            )
            permission_ids = (await connection.execute(
                text("SELECT id,code FROM permissions WHERE code IN ('document.edit','document.download','document.view')")
            )).all()
            role_id = await connection.scalar(
                text("INSERT INTO roles(organization_id,name,code) VALUES (:org,'文档编辑者','task8-editor') RETURNING id"),
                {"org": ORG},
            )
            for permission_id, _ in permission_ids:
                await connection.execute(
                    text("INSERT INTO role_permissions(role_id,permission_id) VALUES (:role,:permission) ON CONFLICT DO NOTHING"),
                    {"role": role_id, "permission": permission_id},
                )
            await connection.execute(
                text("INSERT INTO user_role_bindings(user_id,role_id) VALUES (:user,:role)"),
                {"user": USER, "role": role_id},
            )
    finally:
        await engine.dispose()


async def _cleanup_database() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
    finally:
        await engine.dispose()


def _cleanup_objects() -> None:
    client = _s3_client()
    bucket = os.getenv("MINIO_BUCKET", "docpilot")
    response = client.list_objects_v2(Bucket=bucket, Prefix=f"org/{ORG}/")
    for item in response.get("Contents", []):
        client.delete_object(Bucket=bucket, Key=item["Key"])
    response = client.list_objects_v2(Bucket=bucket, Prefix="tmp/documents/")
    for item in response.get("Contents", []):
        client.delete_object(Bucket=bucket, Key=item["Key"])
    client.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    asyncio.run(_setup_database())
    _cleanup_objects()
    try:
        with TestClient(create_app()) as active:
            login = active.post("/api/v2/auth/login", json={"username": EMAIL, "password": PASSWORD})
            assert login.status_code == 200
            yield active
    finally:
        _cleanup_objects()
        asyncio.run(_cleanup_database())


def _upload(client: TestClient):
    content = SOURCE.read_bytes()
    response = client.post(
        f"/api/v2/spaces/{SPACE}/documents",
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
        files={"file": ("source.docx", content, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"title": "测试文档"},
    )
    return response, content


def test_upload_creates_immutable_version_one_and_minio_object(client: TestClient) -> None:
    response, content = _upload(client)

    assert response.status_code == 201, response.text
    body = response.json()
    expected_key = (
        f"org/{ORG}/space/{SPACE}/document/{body['document_id']}/"
        "version/1/source.docx"
    )
    assert body["version_number"] == 1
    assert body["storage_key"] == expected_key
    assert body["sha256"] == hashlib.sha256(content).hexdigest()
    assert body["size_bytes"] == len(content)
    stored = _s3_client().get_object(Bucket=os.getenv("MINIO_BUCKET", "docpilot"), Key=expected_key)["Body"].read()
    assert stored == content


def test_download_returns_original_bytes(client: TestClient) -> None:
    upload, content = _upload(client)
    assert upload.status_code == 201
    body = upload.json()

    response = client.get(
        f"/api/v2/spaces/{SPACE}/documents/{body['document_id']}/versions/1/download"
    )

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


def test_cross_space_upload_and_download_are_hidden(client: TestClient) -> None:
    denied_upload = client.post(
        f"/api/v2/spaces/{FOREIGN_SPACE}/documents",
        headers={"Idempotency-Key": "task8-cross-space"},
        files={"file": ("source.docx", SOURCE.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"title": "越权文档"},
    )
    upload, _ = _upload(client)
    assert upload.status_code == 201
    document_id = upload.json()["document_id"]
    denied_download = client.get(
        f"/api/v2/spaces/{FOREIGN_SPACE}/documents/{document_id}/versions/1/download"
    )

    assert denied_upload.status_code == 404
    assert denied_download.status_code == 404


def test_invalid_mime_does_not_create_document_or_object(client: TestClient) -> None:
    response = client.post(
        f"/api/v2/spaces/{SPACE}/documents",
        headers={"Idempotency-Key": "task8-invalid-mime"},
        files={"file": ("source.txt", b"not-docx", "text/plain")},
        data={"title": "非法文档"},
    )

    assert response.status_code == 415
    s3 = _s3_client()
    try:
        objects = s3.list_objects_v2(
            Bucket=os.getenv("MINIO_BUCKET", "docpilot"), Prefix=f"org/{ORG}/"
        ).get("KeyCount", 0)
    finally:
        s3.close()
    assert objects == 0


def test_storage_commit_failure_rolls_back_database_and_cleans_temp(
    client: TestClient,
) -> None:
    original: ObjectStorage = client.app.state.object_storage

    class FailingCopyStorage:
        async def upload_file(self, key: str, path: Path, content_type: str) -> None:
            await original.upload_file(key, path, content_type)

        async def copy_object(self, source_key: str, target_key: str) -> None:
            raise RuntimeError("模拟对象提交失败")

        async def delete_object(self, key: str) -> None:
            if key.startswith("tmp/documents/"):
                raise RuntimeError("模拟临时对象删除失败")
            await original.delete_object(key)

        def iter_object(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
            return original.iter_object(key, chunk_size)

        async def close(self) -> None:
            return None

    client.app.state.object_storage = FailingCopyStorage()
    try:
        with pytest.raises(RuntimeError, match="模拟对象提交失败"):
            _upload(client)
    finally:
        client.app.state.object_storage = original

    async def document_count() -> int:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.connect() as connection:
                value = await connection.scalar(
                    text("SELECT count(*) FROM documents WHERE space_id=:space"),
                    {"space": SPACE},
                )
                return int(value or 0)
        finally:
            await engine.dispose()

    assert asyncio.run(document_count()) == 0
    async def cleanup_outbox_count() -> int:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.connect() as connection:
                value = await connection.scalar(
                    text(
                        "SELECT count(*) FROM task_outbox "
                        "WHERE event_type='storage.cleanup.requested'"
                    )
                )
                return int(value or 0)
        finally:
            await engine.dispose()

    assert asyncio.run(cleanup_outbox_count()) >= 1


def test_idempotency_retry_returns_same_version_without_new_object(
    client: TestClient,
) -> None:
    first, _ = _upload(client)
    second, _ = _upload(client)

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    s3 = _s3_client()
    try:
        count = s3.list_objects_v2(
            Bucket=os.getenv("MINIO_BUCKET", "docpilot"), Prefix=f"org/{ORG}/"
        ).get("KeyCount", 0)
    finally:
        s3.close()
    assert count == 1


def test_upload_requires_idempotency_key(client: TestClient) -> None:
    response = client.post(
        f"/api/v2/spaces/{SPACE}/documents",
        files={"file": ("source.docx", SOURCE.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"title": "缺少幂等键"},
    )
    assert response.status_code == 422
