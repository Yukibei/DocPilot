"""内置账号认证 API 的真实 PostgreSQL 集成测试。"""
from __future__ import annotations

import asyncio
import hashlib
from concurrent.futures import ThreadPoolExecutor
import os
from collections.abc import Iterator
from uuid import UUID

import pytest
from argon2 import PasswordHasher
from argon2.low_level import Type
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import create_app

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)

ADMIN_EMAIL = "admin@example.test"
ADMIN_PASSWORD = "Task5-Integration-Only!"
ORGANIZATION_ID = UUID("00000000-0000-0000-0000-000000000501")
USER_ID = UUID("00000000-0000-0000-0000-000000000502")


async def _prepare_database() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    password_hash = PasswordHasher(type=Type.ID).hash(ADMIN_PASSWORD)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash VARCHAR(512)")
            )
            await connection.execute(
                text("DELETE FROM auth_sessions WHERE user_id = :user_id"),
                {"user_id": USER_ID},
            )
            await connection.execute(
                text("DELETE FROM users WHERE id = :user_id"), {"user_id": USER_ID}
            )
            await connection.execute(
                text("DELETE FROM organizations WHERE id = :organization_id"),
                {"organization_id": ORGANIZATION_ID},
            )
            await connection.execute(
                text(
                    "INSERT INTO organizations (id, name, slug) "
                    "VALUES (:id, '认证测试组织', 'task5-auth-test')"
                ),
                {"id": ORGANIZATION_ID},
            )
            await connection.execute(
                text(
                    "INSERT INTO users "
                    "(id, organization_id, email, display_name, status, password_hash) "
                    "VALUES (:id, :organization_id, :email, '集成测试管理员', "
                    "'active', :password_hash)"
                ),
                {
                    "id": USER_ID,
                    "organization_id": ORGANIZATION_ID,
                    "email": ADMIN_EMAIL,
                    "password_hash": password_hash,
                },
            )
    finally:
        await engine.dispose()


async def _cleanup_database() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM auth_sessions WHERE user_id = :user_id"),
                {"user_id": USER_ID},
            )
            await connection.execute(
                text("DELETE FROM users WHERE id = :user_id"), {"user_id": USER_ID}
            )
            await connection.execute(
                text("DELETE FROM organizations WHERE id = :organization_id"),
                {"organization_id": ORGANIZATION_ID},
            )
    finally:
        await engine.dispose()


@pytest.fixture
def prepared_database() -> Iterator[None]:
    asyncio.run(_prepare_database())
    try:
        yield
    finally:
        asyncio.run(_cleanup_database())


@pytest.fixture
def client(prepared_database: None) -> Iterator[TestClient]:
    del prepared_database
    with TestClient(create_app()) as active_client:
        yield active_client


def test_methods_only_publish_enabled_authentication(client: TestClient) -> None:
    response = client.get("/api/v2/auth/methods")

    assert response.status_code == 200
    assert response.json() == [{"method": "password", "label": "密码登录"}]


def test_login_me_logout_closes_revocable_session(
    client: TestClient,
) -> None:
    login = client.post(
        "/api/v2/auth/login",
        json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )

    assert login.status_code == 200
    cookie = login.cookies.get("docpilot_session")
    assert cookie is not None
    set_cookie = login.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" not in set_cookie
    assert login.json()["id"] == str(USER_ID)

    me = client.get("/api/v2/auth/me")
    assert me.status_code == 200
    assert me.json() == {
        "id": str(USER_ID),
        "organization_id": str(ORGANIZATION_ID),
        "email": ADMIN_EMAIL,
        "display_name": "集成测试管理员",
    }

    logout = client.post("/api/v2/auth/logout")
    assert logout.status_code == 204
    assert "max-age=0" in logout.headers["set-cookie"].lower()
    assert client.get("/api/v2/auth/me").status_code == 401


def test_wrong_password_and_unknown_user_share_one_401_response(
    client: TestClient,
) -> None:
    responses = (
        client.post(
            "/api/v2/auth/login",
            json={"username": ADMIN_EMAIL, "password": "Wrong-Password!"},
        ),
        client.post(
            "/api/v2/auth/login",
            json={"username": "missing@example.test", "password": "Wrong-Password!"},
        ),
    )

    assert [response.status_code for response in responses] == [401, 401]
    assert responses[0].json() == responses[1].json()


def test_login_rotates_existing_browser_session(client: TestClient) -> None:
    first = client.post(
        "/api/v2/auth/login",
        json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    first_cookie = first.cookies.get("docpilot_session")

    second = client.post(
        "/api/v2/auth/login",
        json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    second_cookie = second.cookies.get("docpilot_session")

    assert first.status_code == second.status_code == 200
    assert first_cookie and second_cookie and first_cookie != second_cookie
    client.cookies.set("docpilot_session", first_cookie)
    assert client.get("/api/v2/auth/me").status_code == 401
    client.cookies.set("docpilot_session", second_cookie)
    assert client.get("/api/v2/auth/me").status_code == 200


async def _change_session(token: str, assignment: str) -> None:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(f"UPDATE auth_sessions SET {assignment} WHERE token_hash = :hash"),
                {"hash": token_hash},
            )
    finally:
        await engine.dispose()


def test_revoked_session_cookie_is_rejected(client: TestClient) -> None:
    login = client.post(
        "/api/v2/auth/login",
        json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    token = login.cookies.get("docpilot_session")
    assert token

    asyncio.run(_change_session(token, "revoked_at = now()"))

    assert client.get("/api/v2/auth/me").status_code == 401


def test_expired_session_cookie_is_rejected(client: TestClient) -> None:
    login = client.post(
        "/api/v2/auth/login",
        json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    token = login.cookies.get("docpilot_session")
    assert token

    asyncio.run(_change_session(token, "expires_at = now() - interval '1 second'"))

    assert client.get("/api/v2/auth/me").status_code == 401


def test_disabled_user_session_is_rejected(client: TestClient) -> None:
    login = client.post(
        "/api/v2/auth/login",
        json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert login.status_code == 200

    async def disable_user() -> None:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("UPDATE users SET status = 'disabled' WHERE id = :id"),
                    {"id": USER_ID},
                )
        finally:
            await engine.dispose()

    asyncio.run(disable_user())
    assert client.get("/api/v2/auth/me").status_code == 401


def test_concurrent_rotation_allows_only_one_new_session(client: TestClient) -> None:
    initial = client.post(
        "/api/v2/auth/login",
        json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    old_token = initial.cookies.get("docpilot_session")
    assert old_token

    def rotate() -> tuple[int, str | None]:
        with TestClient(create_app()) as competing:
            competing.cookies.set("docpilot_session", old_token)
            response = competing.post(
                "/api/v2/auth/login",
                json={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
            )
            return response.status_code, response.cookies.get("docpilot_session")

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: rotate(), range(2)))

    assert sorted(status for status, _ in results) == [200, 401]
    new_tokens = [token for status, token in results if status == 200 and token]
    assert len(new_tokens) == 1
    client.cookies.set("docpilot_session", old_token)
    assert client.get("/api/v2/auth/me").status_code == 401
    client.cookies.set("docpilot_session", new_tokens[0])
    assert client.get("/api/v2/auth/me").status_code == 200

