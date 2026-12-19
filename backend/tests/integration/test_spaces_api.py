"""空间授权、成员管理与当前空间偏好的真实 PostgreSQL 集成测试。"""
from __future__ import annotations

import asyncio
import os

import pytest
from fastapi.testclient import TestClient
from tests.integration.infrastructure.spaces_support import (
    ADMIN,
    FOREIGN_SPACE,
    FOREIGN_USER,
    MEMBER,
    ORDINARY,
    PERSONAL,
    PRIVATE,
    PROJECT,
    client,
    execute_sql,
    login,
    mutation_counts,
    preference,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)

def test_lists_only_direct_authorized_spaces_with_fixed_kinds_and_roles(client: TestClient) -> None:
    login(client, "spaces-member@example.test")
    response = client.get("/api/v2/spaces")

    assert response.status_code == 200
    assert [(item["kind"], item["role"]) for item in response.json()] == [
        ("personal", "manager"), ("department", "editor"), ("project", "manager")
    ]


def test_space_detail_hides_unauthorized_and_cross_organization_resources(client: TestClient) -> None:
    login(client, "spaces-member@example.test")

    allowed = client.get(f"/api/v2/spaces/{PERSONAL}")
    hidden = client.get(f"/api/v2/spaces/{PRIVATE}")
    foreign = client.get(f"/api/v2/spaces/{FOREIGN_SPACE}")

    assert allowed.status_code == 200
    assert allowed.json()["role"] == "manager"
    assert hidden.status_code == foreign.status_code == 404


def test_space_manager_creates_space_and_idempotently_updates_member(client: TestClient) -> None:
    login(client, "spaces-admin@example.test")
    created = client.post("/api/v2/spaces", json={"name": "新项目空间", "kind": "project"})
    assert created.status_code == 201, created.text
    space_id = created.json()["id"]

    first = client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(ORDINARY), "role": "viewer"},
    )
    second = client.post(
        f"/api/v2/spaces/{space_id}/members",
        json={"user_id": str(ORDINARY), "role": "editor"},
    )
    assert first.status_code == second.status_code == 204

    login(client, "spaces-ordinary@example.test")
    detail = client.get(f"/api/v2/spaces/{space_id}")
    assert detail.status_code == 200
    assert detail.json()["role"] == "editor"


def test_ordinary_user_cannot_manage_and_cross_tenant_404_precedes_permission(client: TestClient) -> None:
    login(client, "spaces-ordinary@example.test")
    before = asyncio.run(mutation_counts())

    create = client.post("/api/v2/spaces", json={"name": "越权空间", "kind": "project"})
    manage = client.post(
        f"/api/v2/spaces/{PRIVATE}/members",
        json={"user_id": str(ORDINARY), "role": "manager"},
    )
    foreign = client.post(
        f"/api/v2/spaces/{FOREIGN_SPACE}/members",
        json={"user_id": str(FOREIGN_USER), "role": "viewer"},
    )

    assert create.status_code == manage.status_code == 403
    assert foreign.status_code == 404
    assert asyncio.run(mutation_counts()) == before


def test_current_space_initializes_once_and_updates_idempotently(client: TestClient) -> None:
    login(client, "spaces-member@example.test")
    assert asyncio.run(preference(MEMBER)) == (0, None)

    first = client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PERSONAL)}
    )
    repeated = client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PERSONAL)}
    )
    updated = client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PROJECT)}
    )

    assert first.status_code == repeated.status_code == updated.status_code == 200
    assert updated.json() == {"current_space_id": str(PROJECT)}
    assert asyncio.run(preference(MEMBER)) == (1, PROJECT)


def test_forbidden_current_space_keeps_previous_preference(client: TestClient) -> None:
    login(client, "spaces-member@example.test")
    assert client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PERSONAL)}
    ).status_code == 200

    hidden = client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PRIVATE)}
    )
    foreign = client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(FOREIGN_SPACE)}
    )

    assert hidden.status_code == 403
    assert foreign.status_code == 404
    assert asyncio.run(preference(MEMBER)) == (1, PERSONAL)


def test_current_space_transaction_rolls_back_on_database_failure(client: TestClient) -> None:
    login(client, "spaces-member@example.test")
    assert client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PERSONAL)}
    ).status_code == 200
    asyncio.run(execute_sql((
        "CREATE FUNCTION task7_reject_preference() RETURNS trigger AS $$ BEGIN "
        "IF NEW.current_space_id = '00000000-0000-0000-0000-000000000713'::uuid "
        "THEN RAISE EXCEPTION 'task7 forced rollback'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql",
        "CREATE TRIGGER trg_task7_reject_preference BEFORE UPDATE ON user_preferences "
        "FOR EACH ROW EXECUTE FUNCTION task7_reject_preference()",
    )))

    response = client.put(
        "/api/v2/users/me/preferences/current-space", json={"space_id": str(PROJECT)}
    )

    assert response.status_code == 500
    assert asyncio.run(preference(MEMBER)) == (1, PERSONAL)
