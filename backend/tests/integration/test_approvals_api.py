"""审批提交、队列、详情与决策 API 集成测试。"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from uuid import UUID

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import create_app

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)

ORG = UUID("00000000-0000-0000-0000-000000001201")
USER = UUID("00000000-0000-0000-0000-000000001202")
SPACE = UUID("00000000-0000-0000-0000-000000001203")
DOCUMENT = UUID("00000000-0000-0000-0000-000000001204")
VERSION = UUID("00000000-0000-0000-0000-000000001205")
EMAIL = "approvals@example.test"
PASSWORD = "Approvals-Integration!"


async def _setup() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    password_hash = PasswordHasher().hash(PASSWORD)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
            await connection.execute(text(
                "INSERT INTO organizations(id,name,slug) VALUES (:org,'审批组织','approvals-api')"
            ), {"org": ORG})
            await connection.execute(text(
                "INSERT INTO users(id,organization_id,email,display_name,status,password_hash) "
                "VALUES (:user,:org,:email,'审批用户','active',:hash)"
            ), {"user": USER, "org": ORG, "email": EMAIL, "hash": password_hash})
            await connection.execute(text(
                "INSERT INTO spaces(id,organization_id,name,kind) VALUES (:space,:org,'审批空间','project')"
            ), {"space": SPACE, "org": ORG, "user": USER})
            await connection.execute(text(
                "INSERT INTO space_memberships(space_id,user_id,access_level) VALUES (:space,:user,'manager')"
            ), {"space": SPACE, "user": USER})
            await connection.execute(text(
                "INSERT INTO documents(id,organization_id,space_id,created_by_user_id,owner_user_id,title,status,idempotency_key) "
                "VALUES (:document,:org,:space,:user,:user,'待审文档','active','approval-doc')"
            ), {"document": DOCUMENT, "org": ORG, "space": SPACE, "user": USER})
            await connection.execute(text(
                "INSERT INTO document_versions(id,document_id,version_number,storage_key,created_by_user_id,original_filename,content_type,size_bytes,sha256) "
                "VALUES (:version,:document,3,'approval/version-3.docx',:user,'version-3.docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document',12,:sha)"
            ), {"document": DOCUMENT, "version": VERSION, "user": USER, "sha": "a" * 64})
            role_id = await connection.scalar(text(
                "INSERT INTO roles(organization_id,name,code) VALUES (:org,'审批员','approval-tester') RETURNING id"
            ), {"org": ORG})
            await connection.execute(text(
                "INSERT INTO role_permissions(role_id,permission_id) "
                "SELECT :role,id FROM permissions WHERE code IN ('approval.submit','approval.review')"
            ), {"role": role_id})
            await connection.execute(text(
                "INSERT INTO user_role_bindings(user_id,role_id) VALUES (:user,:role)"
            ), {"user": USER, "role": role_id})
    finally:
        await engine.dispose()


@pytest.fixture
def client() -> Iterator[TestClient]:
    asyncio.run(_setup())
    try:
        with TestClient(create_app()) as active:
            login = active.post("/api/v2/auth/login", json={"username": EMAIL, "password": PASSWORD})
            assert login.status_code == 200
            yield active
    finally:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async def cleanup() -> None:
            try:
                async with engine.begin() as connection:
                    await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
            finally:
                await engine.dispose()
        asyncio.run(cleanup())


def _submit(client: TestClient):
    return client.post("/api/v2/approvals", json={
        "space_id": str(SPACE), "document_id": str(DOCUMENT),
        "document_version_id": str(VERSION),
    })


def test_submit_and_duplicate_pending_conflict(client: TestClient) -> None:
    first = _submit(client)
    second = _submit(client)
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "pending"
    assert second.status_code == 409


def test_list_and_detail_include_document_version_and_submitter(client: TestClient) -> None:
    approval_id = _submit(client).json()["id"]
    listed = client.get("/api/v2/approvals", params={"space_id": str(SPACE), "status": "pending"})
    detail = client.get(f"/api/v2/approvals/{approval_id}")
    assert listed.status_code == detail.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["document_title"] == "待审文档"
    assert detail.json()["version_number"] == 3
    assert detail.json()["submitted_by_display_name"] == "审批用户"


@pytest.mark.parametrize("action,comment,status_value", [
    ("approve", "同意发布", "approved"),
    ("reject", "格式需要调整", "rejected"),
])
def test_decide_once_and_repeated_decision_conflicts(
    client: TestClient, action: str, comment: str, status_value: str
) -> None:
    approval_id = _submit(client).json()["id"]
    first = client.post(f"/api/v2/approvals/{approval_id}/{action}", json={"comment": comment})
    second = client.post(f"/api/v2/approvals/{approval_id}/{action}", json={"comment": comment})
    assert first.status_code == 200, first.text
    assert first.json()["status"] == status_value
    assert first.json()["comment"] == comment
    assert second.status_code == 409
