"""组织、部门与 RBAC 的真实 PostgreSQL 集成测试。"""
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
ORG_A = UUID("00000000-0000-0000-0000-000000000601")
ORG_B = UUID("00000000-0000-0000-0000-000000000602")
USER_A = UUID("00000000-0000-0000-0000-000000000603")
USER_B = UUID("00000000-0000-0000-0000-000000000604")
USER_C = UUID("00000000-0000-0000-0000-000000000605")
EMAIL_A = "rbac-a@example.test"
EMAIL_C = "rbac-c@example.test"
PASSWORD = "Task6-Integration-Only!"
async def _database_setup() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    password_hash = PasswordHasher().hash(PASSWORD)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM organizations WHERE id IN (:org_a, :org_b)"),
                {"org_a": ORG_A, "org_b": ORG_B},
            )
            await connection.execute(
                text(
                    "INSERT INTO organizations (id, name, slug) VALUES "
                    "(:org_a, 'RBAC 甲组织', 'task6-org-a'), "
                    "(:org_b, 'RBAC 乙组织', 'task6-org-b')"
                ),
                {"org_a": ORG_A, "org_b": ORG_B},
            )
            await connection.execute(
                text(
                    "INSERT INTO users "
                    "(id, organization_id, email, display_name, status, password_hash) "
                    "VALUES (:user_a, :org_a, :email_a, '甲用户', 'active', :hash), "
                    "(:user_b, :org_b, 'rbac-b@example.test', '乙用户', 'active', :hash), "
                    "(:user_c, :org_a, :email_c, '普通用户', 'active', :hash)"
                ),
                {
                    "user_a": USER_A,
                    "user_b": USER_B,
                    "user_c": USER_C,
                    "org_a": ORG_A,
                    "org_b": ORG_B,
                    "email_a": EMAIL_A,
                    "email_c": EMAIL_C,
                    "hash": password_hash,
                },
            )
            await connection.execute(
                text(
                    "WITH permission AS ("
                    "INSERT INTO permissions (code, description) VALUES ('space.manage', '管理空间') "
                    "ON CONFLICT (code) DO UPDATE SET description=EXCLUDED.description RETURNING id), "
                    "role AS (INSERT INTO roles (organization_id, name, code) "
                    "VALUES (:org_a, '系统管理员', 'system-admin') RETURNING id), "
                    "grant_permission AS (INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT role.id, permission.id FROM role, permission) "
                    "INSERT INTO user_role_bindings (user_id, role_id) SELECT :user_a, role.id FROM role"
                ),
                {"org_a": ORG_A, "user_a": USER_A},
            )
    finally:
        await engine.dispose()
async def _database_cleanup() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM organizations WHERE id IN (:org_a, :org_b)"),
                {"org_a": ORG_A, "org_b": ORG_B},
            )
    finally:
        await engine.dispose()
async def _mutation_counts() -> tuple[int, int, int, int, int]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            values = await connection.execute(
                text(
                    "SELECT "
                    "(SELECT count(*) FROM departments WHERE organization_id=:org), "
                    "(SELECT count(*) FROM department_memberships dm JOIN departments d ON d.id=dm.department_id WHERE d.organization_id=:org), "
                    "(SELECT count(*) FROM roles WHERE organization_id=:org), "
                    "(SELECT count(*) FROM user_role_bindings urb JOIN roles r ON r.id=urb.role_id WHERE r.organization_id=:org), "
                    "(SELECT count(*) FROM department_role_bindings drb JOIN roles r ON r.id=drb.role_id WHERE r.organization_id=:org)"
                ),
                {"org": ORG_A},
            )
            row = values.one()
            return (
                int(row[0]),
                int(row[1]),
                int(row[2]),
                int(row[3]),
                int(row[4]),
            )
    finally:
        await engine.dispose()
@pytest.fixture
def client() -> Iterator[TestClient]:
    asyncio.run(_database_setup())
    try:
        with TestClient(create_app()) as active_client:
            login = active_client.post(
                "/api/v2/auth/login",
                json={"username": EMAIL_A, "password": PASSWORD},
            )
            assert login.status_code == 200
            yield active_client
    finally:
        asyncio.run(_database_cleanup())
@pytest.fixture
def ordinary_client() -> Iterator[TestClient]:
    asyncio.run(_database_setup())
    try:
        with TestClient(create_app()) as active_client:
            login = active_client.post(
                "/api/v2/auth/login",
                json={"username": EMAIL_C, "password": PASSWORD},
            )
            assert login.status_code == 200
            yield active_client
    finally:
        asyncio.run(_database_cleanup())
def _create_department(
    client: TestClient, name: str, parent_id: str | None = None
) -> dict[str, object]:
    response = client.post(
        f"/api/v2/organizations/{ORG_A}/departments",
        json={"name": name, "parent_id": parent_id},
    )
    assert response.status_code == 201, response.text
    return response.json()
def _create_role(
    client: TestClient, code: str, permissions: list[str]
) -> dict[str, object]:
    response = client.post(
        f"/api/v2/organizations/{ORG_A}/roles",
        json={"name": code, "code": code, "permission_codes": permissions},
    )
    assert response.status_code == 201, response.text
    return response.json()
def test_department_tree_and_membership(client: TestClient) -> None:
    root = _create_department(client, "研发中心")
    child = _create_department(client, "平台组", str(root["id"]))
    member = client.post(
        f"/api/v2/organizations/{ORG_A}/departments/{child['id']}/members",
        json={"user_id": str(USER_A)},
    )

    tree = client.get(f"/api/v2/organizations/{ORG_A}/departments/tree")

    assert member.status_code == 204
    assert tree.status_code == 200
    assert tree.json() == [
        {
            "id": root["id"],
            "name": "研发中心",
            "parent_id": None,
            "children": [
                {
                    "id": child["id"],
                    "name": "平台组",
                    "parent_id": root["id"],
                    "children": [],
                }
            ],
        }
    ]
def test_direct_and_department_roles_aggregate_without_duplicates(
    client: TestClient,
) -> None:
    department = _create_department(client, "安全组")
    assert client.post(
        f"/api/v2/organizations/{ORG_A}/departments/{department['id']}/members",
        json={"user_id": str(USER_A)},
    ).status_code == 204
    direct = _create_role(client, "direct-editor", ["document.view", "document.edit"])
    inherited = _create_role(
        client, "department-reviewer", ["document.view", "approval.review"]
    )

    direct_binding = client.post(
        f"/api/v2/organizations/{ORG_A}/roles/{direct['id']}/users",
        json={"user_id": str(USER_A)},
    )
    department_binding = client.post(
        f"/api/v2/organizations/{ORG_A}/roles/{inherited['id']}/departments",
        json={"department_id": department["id"]},
    )
    permissions = client.get(
        f"/api/v2/organizations/{ORG_A}/users/{USER_A}/permissions"
    )

    assert direct_binding.status_code == department_binding.status_code == 204
    assert permissions.status_code == 200
    assert permissions.json() == {
        "permissions": [
            "approval.review",
            "document.edit",
            "document.view",
            "space.manage",
        ]
    }
def test_require_permission_allows_bootstrap_admin(client: TestClient) -> None:
    assert client.get(f"/api/v2/organizations/{ORG_A}/manage-check").status_code == 204
def test_require_permission_denies_ordinary_user(
    ordinary_client: TestClient,
) -> None:
    assert ordinary_client.get(
        f"/api/v2/organizations/{ORG_A}/manage-check"
    ).status_code == 403
def test_cross_organization_resources_return_404(client: TestClient) -> None:
    organization = client.get(f"/api/v2/organizations/{ORG_B}")
    foreign_user = client.get(
        f"/api/v2/organizations/{ORG_A}/users/{USER_B}/permissions"
    )

    assert organization.status_code == 404
    assert foreign_user.status_code == 404
def test_ordinary_user_cannot_mutate_rbac_or_bootstrap(
    ordinary_client: TestClient,
) -> None:
    missing_id = "00000000-0000-0000-0000-000000000699"
    before = asyncio.run(_mutation_counts())
    attempts = [
        ordinary_client.post(
            f"/api/v2/organizations/{ORG_A}/departments",
            json={"name": "越权部门", "parent_id": None},
        ),
        ordinary_client.post(
            f"/api/v2/organizations/{ORG_A}/departments/{missing_id}/members",
            json={"user_id": str(USER_C)},
        ),
        ordinary_client.post(
            f"/api/v2/organizations/{ORG_A}/roles",
            json={
                "name": "越权管理员",
                "code": "illegal-admin",
                "permission_codes": ["space.manage"],
            },
        ),
        ordinary_client.post(
            f"/api/v2/organizations/{ORG_A}/roles/{missing_id}/users",
            json={"user_id": str(USER_C)},
        ),
        ordinary_client.post(
            f"/api/v2/organizations/{ORG_A}/roles/{missing_id}/departments",
            json={"department_id": missing_id},
        ),
    ]

    assert [response.status_code for response in attempts] == [403] * 5, [
        response.text for response in attempts
    ]
    assert asyncio.run(_mutation_counts()) == before
    assert ordinary_client.get(
        f"/api/v2/organizations/{ORG_A}/users/{USER_C}/permissions"
    ).json() == {"permissions": []}
def test_cross_organization_404_precedes_write_permission_check(
    ordinary_client: TestClient,
) -> None:
    response = ordinary_client.post(
        f"/api/v2/organizations/{ORG_B}/departments",
        json={"name": "不可枚举", "parent_id": None},
    )

    assert response.status_code == 404
