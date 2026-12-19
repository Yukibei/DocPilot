"""任务列表、可见性、筛选分页与取消的真实集成测试。"""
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

ORG = UUID("00000000-0000-0000-0000-000000001101")
USER = UUID("00000000-0000-0000-0000-000000001102")
OTHER = UUID("00000000-0000-0000-0000-000000001103")
SPACE = UUID("00000000-0000-0000-0000-000000001104")
HIDDEN_SPACE = UUID("00000000-0000-0000-0000-000000001105")
OWN_QUEUED = UUID("00000000-0000-0000-0000-000000001106")
OWN_RUNNING = UUID("00000000-0000-0000-0000-000000001107")
OTHER_TASK = UUID("00000000-0000-0000-0000-000000001108")
HIDDEN_TASK = UUID("00000000-0000-0000-0000-000000001109")
EMAIL = "task-list@example.test"
PASSWORD = "Task-List-Integration!"


async def _execute(statement: str, parameters: dict[str, object] | None = None) -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(text(statement), parameters or {})
    finally:
        await engine.dispose()


async def _setup() -> None:
    password_hash = PasswordHasher().hash(PASSWORD)
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
            await connection.execute(text(
                "INSERT INTO organizations(id,name,slug) VALUES (:org,'任务列表组织','task-list')"
            ), {"org": ORG})
            await connection.execute(text(
                "INSERT INTO users(id,organization_id,email,display_name,status,password_hash) VALUES "
                "(:user,:org,:email,'当前用户','active',:hash),"
                "(:other,:org,'task-list-other@example.test','其他用户','active',:hash)"
            ), {"user": USER, "other": OTHER, "org": ORG, "email": EMAIL, "hash": password_hash})
            await connection.execute(text(
                "INSERT INTO spaces(id,organization_id,name,kind) VALUES "
                "(:space,:org,'当前空间','project'),(:hidden,:org,'隐藏空间','project')"
            ), {"space": SPACE, "hidden": HIDDEN_SPACE, "org": ORG})
            await connection.execute(text(
                "INSERT INTO space_memberships(space_id,user_id,access_level) VALUES "
                "(:space,:user,'editor'),(:space,:other,'editor'),(:hidden,:other,'manager')"
            ), {"space": SPACE, "hidden": HIDDEN_SPACE, "user": USER, "other": OTHER})
            await connection.execute(text(
                "INSERT INTO tasks(id,organization_id,actor_user_id,space_id,task_type,status,stage,payload,available_at,created_at) VALUES "
                "(:queued,:org,:user,:space,'health_probe','queued','queued','{\"kind\":\"health_probe\"}',now(),now()-interval '1 minute'),"
                "(:running,:org,:user,:space,'health_probe','running','running','{\"kind\":\"health_probe\"}',now(),now()-interval '2 minute'),"
                "(:other_task,:org,:other,:space,'health_probe','queued','queued','{\"kind\":\"health_probe\"}',now(),now()-interval '3 minute'),"
                "(:hidden_task,:org,:other,:hidden,'health_probe','queued','queued','{\"kind\":\"health_probe\"}',now(),now()-interval '4 minute')"
            ), {
                "queued": OWN_QUEUED, "running": OWN_RUNNING, "other_task": OTHER_TASK,
                "hidden_task": HIDDEN_TASK, "org": ORG, "user": USER, "other": OTHER,
                "space": SPACE, "hidden": HIDDEN_SPACE,
            })
    finally:
        await engine.dispose()


@pytest.fixture
def client() -> Iterator[TestClient]:
    asyncio.run(_setup())
    try:
        with TestClient(create_app()) as active:
            login = active.post(
                "/api/v2/auth/login",
                json={"username": EMAIL, "password": PASSWORD},
            )
            assert login.status_code == 200
            yield active
    finally:
        asyncio.run(_execute("DELETE FROM organizations WHERE id=:id", {"id": ORG}))


def test_list_filters_space_status_and_paginates_own_tasks(client: TestClient) -> None:
    response = client.get(
        "/api/v2/tasks",
        params={"space_id": str(SPACE), "status": "queued", "page": 1, "page_size": 1},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["page"] == body["page_size"] == 1
    assert [item["id"] for item in body["items"]] == [str(OWN_QUEUED)]
    assert body["items"][0]["actor_display_name"] == "当前用户"
    assert body["items"][0]["can_cancel"] is True


def test_space_manager_sees_member_tasks_but_not_other_spaces(client: TestClient) -> None:
    asyncio.run(_execute(
        "UPDATE space_memberships SET access_level='manager' WHERE space_id=:space AND user_id=:user",
        {"space": SPACE, "user": USER},
    ))

    body = client.get("/api/v2/tasks", params={"space_id": str(SPACE)}).json()

    assert body["total"] == 3
    assert {item["id"] for item in body["items"]} == {
        str(OWN_QUEUED), str(OWN_RUNNING), str(OTHER_TASK)
    }
    assert str(HIDDEN_TASK) not in {item["id"] for item in body["items"]}


def test_running_task_cancel_returns_conflict(client: TestClient) -> None:
    response = client.post(f"/api/v2/tasks/{OWN_RUNNING}/cancel")
    assert response.status_code == 409
