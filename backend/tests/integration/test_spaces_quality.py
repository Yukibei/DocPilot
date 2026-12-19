"""空间归属、对象级管理与并发授权的质量回归测试。"""
from __future__ import annotations

import asyncio
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.infrastructure.spaces_support import (
    ADMIN,
    DEPT_A,
    DEPT_B,
    DEPARTMENT,
    FOREIGN_USER,
    MEMBER,
    ORDINARY,
    PERSONAL,
    PROJECT,
    client,
    execute_sql,
    login,
    preference,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)


def _create_space(client: TestClient, payload: dict[str, str]) -> object:
    response = client.post("/api/v2/spaces", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_create_validates_kind_bindings_tenant_and_trimmed_name(client: TestClient) -> None:
    login(client, "spaces-admin@example.test")
    invalid = [
        {"name": "   ", "kind": "project"},
        {"name": "缺少所有者", "kind": "personal"},
        {"name": "项目错误所有者", "kind": "project", "owner_user_id": str(ORDINARY)},
        {"name": "部门错误所有者", "kind": "department", "owner_user_id": str(ORDINARY)},
    ]
    assert [client.post("/api/v2/spaces", json=item).status_code for item in invalid] == [422] * 4
    assert client.post(
        "/api/v2/spaces",
        json={"name": "外部个人", "kind": "personal", "owner_user_id": str(FOREIGN_USER)},
    ).status_code == 404
    assert client.post(
        "/api/v2/spaces",
        json={"name": "外部部门", "kind": "department", "department_id": str(DEPT_B)},
    ).status_code == 404

    first = client.post(
        "/api/v2/spaces",
        json={"name": "个人专属", "kind": "personal", "owner_user_id": str(ORDINARY)},
    )
    duplicate = client.post(
        "/api/v2/spaces",
        json={"name": "第二个人空间", "kind": "personal", "owner_user_id": str(ORDINARY)},
    )
    assert first.status_code == 201
    assert duplicate.status_code == 409


def test_personal_space_has_unique_owner_manager_and_cannot_be_shared(client: TestClient) -> None:
    login(client, "spaces-admin@example.test")
    space_id = _create_space(client, {
        "name": "所有者空间", "kind": "personal", "owner_user_id": str(ORDINARY)
    })
    share = client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(MEMBER), "role": "manager"},
    )
    downgrade = client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(ORDINARY), "role": "viewer"},
    )
    assert share.status_code == downgrade.status_code == 409

    login(client, "spaces-ordinary@example.test")
    detail = client.get(f"/api/v2/spaces/{space_id}")
    assert detail.status_code == 200
    assert detail.json()["role"] == "manager"


def test_department_access_is_derived_and_members_must_belong_to_department(client: TestClient) -> None:
    asyncio.run(execute_sql(
        "DELETE FROM space_memberships WHERE space_id=:space AND user_id=:user",
        {"space": DEPARTMENT, "user": MEMBER},
    ))
    space_id = DEPARTMENT

    login(client, "spaces-member@example.test")
    detail = client.get(f"/api/v2/spaces/{space_id}")
    assert detail.status_code == 200
    assert detail.json()["role"] == "viewer"

    login(client, "spaces-admin@example.test")
    allowed = client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(MEMBER), "role": "editor"},
    )
    forbidden = client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(ORDINARY), "role": "viewer"},
    )
    assert allowed.status_code == 204
    assert forbidden.status_code == 409


def test_space_manager_or_organization_manager_can_manage_members(client: TestClient) -> None:
    login(client, "spaces-admin@example.test")
    space_id = _create_space(client, {"name": "协作项目", "kind": "project"})
    assert client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(MEMBER), "role": "manager"},
    ).status_code == 204

    login(client, "spaces-member@example.test")
    assert client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(ORDINARY), "role": "editor"},
    ).status_code == 204

    login(client, "spaces-ordinary@example.test")
    assert client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(MEMBER), "role": "viewer"},
    ).status_code == 403


def test_last_manager_cannot_be_downgraded(client: TestClient) -> None:
    login(client, "spaces-admin@example.test")
    space_id = _create_space(client, {"name": "经理保护项目", "kind": "project"})
    last = client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(ADMIN), "role": "viewer"},
    )
    assert last.status_code == 409
    assert client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(MEMBER), "role": "manager"},
    ).status_code == 204
    assert client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(ADMIN), "role": "viewer"},
    ).status_code == 204


async def _hold_membership_revocation(ready: threading.Event, release: threading.Event) -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM space_memberships WHERE space_id=:space AND user_id=:user"),
                {"space": PROJECT, "user": MEMBER},
            )
            ready.set()
            await asyncio.to_thread(release.wait)
    finally:
        await engine.dispose()


def test_current_space_waits_for_concurrent_revocation_and_keeps_old_value(client: TestClient) -> None:
    login(client, "spaces-member@example.test")
    assert client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PERSONAL)}
    ).status_code == 200
    ready, release = threading.Event(), threading.Event()
    with ThreadPoolExecutor(max_workers=2) as pool:
        revocation = pool.submit(asyncio.run, _hold_membership_revocation(ready, release))
        assert ready.wait(timeout=5)
        update = pool.submit(
            client.put,
            "/api/v2/users/me/preferences/current-space",
            json={"space_id": str(PROJECT)},
        )
        time.sleep(0.2)
        assert not update.done(), "授权更新没有等待并发撤权事务"
        release.set()
        revocation.result(timeout=5)
        response = update.result(timeout=5)
    assert response.status_code == 403
    assert asyncio.run(preference(MEMBER)) == (1, PERSONAL)
