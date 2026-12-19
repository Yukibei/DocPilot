"""企业工作台汇总 API 的真实 PostgreSQL 测试。"""
from __future__ import annotations

import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.modules.spaces.access import lock_space_access
from app.core.config.database import DatabaseSettings
from app.infrastructure.database.session import create_database_engine, create_session_factory

from tests.integration.infrastructure.spaces_support import (
    FOREIGN_SPACE,
    MEMBER,
    PERSONAL,
    PROJECT,
    login,
    client,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)

DOCUMENT = UUID("00000000-0000-0000-0000-000000001001")
VERSION = UUID("00000000-0000-0000-0000-000000001002")
TASK = UUID("00000000-0000-0000-0000-000000001003")
OTHER_TASK = UUID("00000000-0000-0000-0000-000000001004")
VERSION_TWO = UUID("00000000-0000-0000-0000-000000001005")
APPROVAL = UUID("00000000-0000-0000-0000-000000001006")


async def _prepare_dashboard_rows() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(text(
                "INSERT INTO documents(id,space_id,organization_id,created_by_user_id,title,status) "
                "SELECT :document,:space,organization_id,:user,'工作台文档','active' "
                "FROM spaces WHERE id=:space"
            ), {"document": DOCUMENT, "space": PROJECT, "user": MEMBER})
            await connection.execute(text(
                "INSERT INTO document_versions(id,document_id,version_number,storage_key,created_by_user_id) "
                "VALUES (:version,:document,1,:key,:user)"
            ), {
                "version": VERSION, "document": DOCUMENT,
                "key": f"dashboard/{VERSION}.docx", "user": MEMBER,
            })
            await connection.execute(text(
                "INSERT INTO tasks(id,organization_id,actor_user_id,space_id,task_type,payload,status,stage) "
                "SELECT :task,organization_id,:user,id,'health_probe','{\"kind\":\"health_probe\"}',"
                "'running','running' FROM spaces WHERE id=:space"
            ), {"task": TASK, "space": PROJECT, "user": MEMBER})
            await connection.execute(text(
                "INSERT INTO tasks(id,organization_id,actor_user_id,space_id,task_type,payload,status,stage) "
                "SELECT :task,organization_id,:actor,id,'health_probe','{\"kind\":\"health_probe\"}',"
                "'running','running' FROM spaces WHERE id=:space"
            ), {"task": OTHER_TASK, "space": PROJECT, "actor": UUID("00000000-0000-0000-0000-000000000703")})
            await connection.execute(text(
                "INSERT INTO approval_requests(id,organization_id,space_id,document_id,document_version_id,submitted_by_user_id,status) "
                "SELECT :approval,organization_id,:space,:document,:version,:user,'pending' "
                "FROM spaces WHERE id=:space"
            ), {
                "approval": APPROVAL, "space": PROJECT, "document": DOCUMENT,
                "version": VERSION, "user": MEMBER,
            })
    finally:
        await engine.dispose()


async def _grant_document_view() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            permission_id = await connection.scalar(text(
                "INSERT INTO permissions(code,description) VALUES ('document.view','') "
                "ON CONFLICT(code) DO UPDATE SET description=EXCLUDED.description RETURNING id"
            ))
            role_id = await connection.scalar(text(
                "INSERT INTO roles(organization_id,name,code) "
                "SELECT organization_id,'Dashboard查看','dashboard-view' FROM spaces "
                "WHERE id=:space RETURNING id"
            ), {"space": PROJECT})
            await connection.execute(text(
                "INSERT INTO role_permissions(role_id,permission_id) VALUES (:role,:permission)"
            ), {"role": role_id, "permission": permission_id})
            await connection.execute(text(
                "INSERT INTO user_role_bindings(user_id,role_id) VALUES (:user,:role)"
            ), {"role": role_id, "user": MEMBER})
    finally:
        await engine.dispose()


def test_dashboard_summary_is_strongly_typed_and_space_scoped(client) -> None:
    asyncio.run(_prepare_dashboard_rows())
    asyncio.run(_grant_document_view())
    login(client, "spaces-member@example.test")

    response = client.get("/api/v2/dashboard/summary", params={"space_id": str(PROJECT)})

    assert response.status_code == 200
    body = response.json()
    assert body["pending_approvals"][0]["approval_id"] == str(APPROVAL)
    assert body["pending_approvals"][0]["document_title"] == "工作台文档"
    assert body["pending_approvals"][0]["version_number"] == 1
    assert body["pending_approvals"][0]["submitted_by_display_name"] == "空间成员"
    assert body["notifications"] == []
    assert body["recent_documents"][0] == {
        "document_id": str(DOCUMENT), "space_id": str(PROJECT),
        "title": "工作台文档", "version_number": 1,
        "modified_by_user_id": str(MEMBER),
        "modified_at": body["recent_documents"][0]["modified_at"],
    }
    assert {item["task_id"] for item in body["editing_tasks"]} == {
        str(TASK), str(OTHER_TASK)
    }
    assert {item["space_id"] for item in body["favorite_spaces"]} >= {
        str(PERSONAL), str(PROJECT)
    }


def test_dashboard_summary_hides_unauthorized_space(client) -> None:
    login(client, "spaces-member@example.test")
    response = client.get(
        "/api/v2/dashboard/summary", params={"space_id": str(FOREIGN_SPACE)}
    )
    assert response.status_code == 404


def test_dashboard_viewer_sees_only_own_tasks_and_no_documents_without_view(client) -> None:
    asyncio.run(_prepare_dashboard_rows())
    login(client, "spaces-member@example.test")
    response = client.get(
        "/api/v2/dashboard/summary", params={"space_id": str(PERSONAL)}
    )
    assert response.status_code == 200
    assert response.json()["recent_documents"] == []
    assert all(
        item["task_id"] != str(OTHER_TASK)
        for item in response.json()["editing_tasks"]
    )


def test_dashboard_manager_sees_all_tasks_and_only_latest_document_version(client) -> None:
    asyncio.run(_prepare_dashboard_rows())
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async def add_version() -> None:
        try:
            async with engine.begin() as connection:
                await connection.execute(text(
                    "INSERT INTO document_versions(id,document_id,version_number,storage_key,created_by_user_id) "
                    "VALUES (:id,:document,2,:key,:user)"
                ), {"id": VERSION_TWO, "document": DOCUMENT, "key": f"dashboard/{VERSION_TWO}.docx", "user": MEMBER})
        finally:
            await engine.dispose()
    asyncio.run(add_version())
    asyncio.run(_grant_document_view())
    login(client, "spaces-member@example.test")
    body = client.get(
        "/api/v2/dashboard/summary", params={"space_id": str(PROJECT)}
    ).json()
    assert {item["task_id"] for item in body["editing_tasks"]} >= {str(TASK), str(OTHER_TASK)}
    assert [item["version_number"] for item in body["recent_documents"]] == [2]


def test_dashboard_access_snapshot_blocks_concurrent_membership_revocation(client) -> None:
    snapshot_locked = Event()
    async def hold_snapshot() -> None:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        factory = create_session_factory(engine)
        try:
            async with factory() as session:
                transaction = await session.begin()
                snapshot = await lock_space_access(
                    session, UUID("00000000-0000-0000-0000-000000000701"),
                    MEMBER, PROJECT,
                )
                assert snapshot is not None
                snapshot_locked.set()
                await asyncio.sleep(0.5)
                await transaction.commit()
        finally:
            await engine.dispose()

    async def revoke() -> None:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                await connection.execute(text(
                    "DELETE FROM space_memberships WHERE space_id=:space AND user_id=:user"
                ), {"space": PROJECT, "user": MEMBER})
        finally:
            await engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        locked = pool.submit(asyncio.run, hold_snapshot())
        if not snapshot_locked.wait(timeout=2):
            locked.result(timeout=1)
            raise AssertionError("访问快照未及时建立")
        removal = pool.submit(asyncio.run, revoke())
        time.sleep(0.15)
        assert removal.done() is False
        locked.result(timeout=3)
        removal.result(timeout=3)


def test_dashboard_request_after_membership_revocation_returns_404(client) -> None:
    async def revoke() -> None:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                await connection.execute(text(
                    "DELETE FROM space_memberships WHERE space_id=:space AND user_id=:user"
                ), {"space": PROJECT, "user": MEMBER})
        finally:
            await engine.dispose()

    asyncio.run(revoke())
    login(client, "spaces-member@example.test")
    response = client.get(
        "/api/v2/dashboard/summary", params={"space_id": str(PROJECT)}
    )
    assert response.status_code == 404
