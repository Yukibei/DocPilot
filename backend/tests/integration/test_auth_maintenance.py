"""认证密码升级与开发管理员种子集成测试。"""
from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path

from argon2 import PasswordHasher
from argon2.low_level import Type
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.test_auth_api import (
    ADMIN_EMAIL, ADMIN_PASSWORD, ORGANIZATION_ID, USER_ID, client,
    prepared_database,
)

ROOT = Path(__file__).resolve().parents[3]


def test_successful_login_upgrades_legacy_argon2_parameters(client: TestClient) -> None:
    legacy_hash = PasswordHasher(
        time_cost=1, memory_cost=8192, parallelism=1,
        hash_len=16, salt_len=8, type=Type.ID,
    ).hash(ADMIN_PASSWORD)

    async def exercise() -> str:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                await connection.execute(text(
                    "UPDATE users SET password_hash=:hash WHERE id=:id"
                ), {"hash": legacy_hash, "id": USER_ID})
            assert client.post("/api/v2/auth/login", json={
                "username": ADMIN_EMAIL, "password": ADMIN_PASSWORD,
            }).status_code == 200
            async with engine.connect() as connection:
                return str(await connection.scalar(text(
                    "SELECT password_hash FROM users WHERE id=:id"
                ), {"id": USER_ID}))
        finally:
            await engine.dispose()

    assert asyncio.run(exercise()) != legacy_hash


def test_seed_reads_password_from_stdin_and_revokes_existing_sessions(
    client: TestClient,
) -> None:
    assert client.post("/api/v2/auth/login", json={
        "username": ADMIN_EMAIL, "password": ADMIN_PASSWORD,
    }).status_code == 200
    environment = os.environ.copy()
    environment.pop("DOCPILOT_ADMIN_PASSWORD", None)
    result = subprocess.run(
        [
            "bash", "scripts/backend/db/seed-dev.sh", "--yes",
            "--admin-email", ADMIN_EMAIL, "--organization-slug", "task5-auth-test",
            "--organization-name", "认证测试组织",
        ],
        cwd=ROOT, env=environment, input=ADMIN_PASSWORD + "\n",
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert ADMIN_PASSWORD not in result.stdout + result.stderr
    assert client.get("/api/v2/auth/me").status_code == 401
    client.cookies.clear()
    assert client.post("/api/v2/auth/login", json={
        "username": ADMIN_EMAIL, "password": ADMIN_PASSWORD,
    }).status_code == 200
    assert client.get(
        f"/api/v2/organizations/{ORGANIZATION_ID}/manage-check"
    ).status_code == 204


__all__ = ["client", "prepared_database"]
