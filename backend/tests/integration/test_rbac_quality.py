"""RBAC 质量与并发边界的真实 PostgreSQL 测试。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from tests.integration.test_rbac import (
    ORG_A,
    ORG_B,
    USER_A,
    USER_C,
    _create_department,
    _create_role,
    client,
    ordinary_client,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)


def test_role_permissions_reject_empty_and_duplicates(client: TestClient) -> None:
    payload = {"name": "非法角色", "code": "invalid-role"}
    empty = client.post(
        f"/api/v2/organizations/{ORG_A}/roles",
        json={**payload, "permission_codes": []},
    )
    duplicate = client.post(
        f"/api/v2/organizations/{ORG_A}/roles",
        json={**payload, "permission_codes": ["document.view", "document.view"]},
    )
    unknown = client.post(
        f"/api/v2/organizations/{ORG_A}/roles",
        json={**payload, "permission_codes": ["unknown.permission"]},
    )

    assert [empty.status_code, duplicate.status_code, unknown.status_code] == [422] * 3


def test_self_can_read_permissions_but_other_user_requires_manage(
    ordinary_client: TestClient,
) -> None:
    own = ordinary_client.get(
        f"/api/v2/organizations/{ORG_A}/users/{USER_C}/permissions"
    )
    other = ordinary_client.get(
        f"/api/v2/organizations/{ORG_A}/users/{USER_A}/permissions"
    )
    foreign = ordinary_client.get(
        f"/api/v2/organizations/{ORG_B}/users/{USER_A}/permissions"
    )

    assert own.status_code == 200
    assert other.status_code == 403
    assert foreign.status_code == 404


def test_repeated_bindings_are_idempotent(client: TestClient) -> None:
    department = _create_department(client, "幂等部门")
    role = _create_role(client, "idempotent-role", ["document.view"])
    requests = (
        (
            f"/api/v2/organizations/{ORG_A}/departments/{department['id']}/members",
            {"user_id": str(USER_A)},
        ),
        (
            f"/api/v2/organizations/{ORG_A}/roles/{role['id']}/users",
            {"user_id": str(USER_A)},
        ),
        (
            f"/api/v2/organizations/{ORG_A}/roles/{role['id']}/departments",
            {"department_id": department["id"]},
        ),
    )

    statuses = [
        client.post(path, json=payload).status_code
        for path, payload in requests
        for _ in range(2)
    ]
    assert statuses == [204] * 6


def test_concurrent_duplicate_membership_is_idempotent(client: TestClient) -> None:
    department = _create_department(client, "并发部门")
    cookie = client.cookies.get("docpilot_session")
    assert cookie

    def bind() -> int:
        with TestClient(create_app()) as competing:
            competing.cookies.set("docpilot_session", cookie)
            return competing.post(
                f"/api/v2/organizations/{ORG_A}/departments/{department['id']}/members",
                json={"user_id": str(USER_A)},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _: bind(), range(2)))

    assert statuses == [204, 204]
