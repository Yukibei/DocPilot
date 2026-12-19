"""空间真实 PostgreSQL 测试的共享数据与客户端。"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator, Mapping
from uuid import UUID

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import create_app

ORG_A = UUID("00000000-0000-0000-0000-000000000701")
ORG_B = UUID("00000000-0000-0000-0000-000000000702")
ADMIN = UUID("00000000-0000-0000-0000-000000000703")
MEMBER = UUID("00000000-0000-0000-0000-000000000704")
ORDINARY = UUID("00000000-0000-0000-0000-000000000705")
FOREIGN_USER = UUID("00000000-0000-0000-0000-000000000706")
DEPT_A = UUID("00000000-0000-0000-0000-000000000707")
DEPT_B = UUID("00000000-0000-0000-0000-000000000708")
PERSONAL = UUID("00000000-0000-0000-0000-000000000711")
DEPARTMENT = UUID("00000000-0000-0000-0000-000000000712")
PROJECT = UUID("00000000-0000-0000-0000-000000000713")
PRIVATE = UUID("00000000-0000-0000-0000-000000000714")
FOREIGN_SPACE = UUID("00000000-0000-0000-0000-000000000715")
PASSWORD = "Task7-Integration-Only!"


async def execute_sql(
    statements: str | tuple[str, ...], parameters: Mapping[str, object] | None = None
) -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            for statement in (statements,) if isinstance(statements, str) else statements:
                await connection.execute(text(statement), dict(parameters or {}))
    finally:
        await engine.dispose()


async def database_setup() -> None:
    password_hash = PasswordHasher().hash(PASSWORD)
    await execute_sql(
        (
            "DELETE FROM organizations WHERE id IN (:org_a,:org_b)",
            "INSERT INTO organizations (id,name,slug) VALUES "
            "(:org_a,'空间甲组织','task7-org-a'),(:org_b,'空间乙组织','task7-org-b')",
            "INSERT INTO departments (id,organization_id,name) VALUES "
            "(:dept_a,:org_a,'研发部'),(:dept_b,:org_b,'外部部门')",
            "INSERT INTO users (id,organization_id,email,display_name,status,password_hash) VALUES "
            "(:admin,:org_a,'spaces-admin@example.test','空间管理员','active',:hash),"
            "(:member,:org_a,'spaces-member@example.test','空间成员','active',:hash),"
            "(:ordinary,:org_a,'spaces-ordinary@example.test','普通用户','active',:hash),"
            "(:foreign_user,:org_b,'spaces-foreign@example.test','外部用户','active',:hash)",
            "INSERT INTO department_memberships (department_id,user_id) VALUES (:dept_a,:member)",
            "INSERT INTO spaces (id,organization_id,name,kind,owner_user_id,department_id) VALUES "
            "(:personal,:org_a,'个人空间','personal',:member,NULL),"
            "(:department,:org_a,'部门空间','department',NULL,:dept_a),"
            "(:project,:org_a,'项目空间','project',NULL,NULL),"
            "(:private,:org_a,'未授权空间','project',NULL,NULL),"
            "(:foreign_space,:org_b,'外部空间','project',NULL,NULL)",
            "INSERT INTO space_memberships (space_id,user_id,access_level) VALUES "
            "(:personal,:member,'manager'),(:department,:member,'editor'),"
            "(:project,:member,'manager')",
            "WITH permission AS (INSERT INTO permissions (code,description) VALUES "
            "('space.manage','管理空间') ON CONFLICT (code) DO UPDATE "
            "SET description=EXCLUDED.description RETURNING id),"
            "role AS (INSERT INTO roles (organization_id,name,code) VALUES "
            "(:org_a,'空间系统管理员','task7-system-admin') RETURNING id),"
            "grant_permission AS (INSERT INTO role_permissions (role_id,permission_id) "
            "SELECT role.id,permission.id FROM role,permission) "
            "INSERT INTO user_role_bindings (user_id,role_id) SELECT :admin,role.id FROM role",
        ),
        {
            "org_a": ORG_A, "org_b": ORG_B, "admin": ADMIN, "member": MEMBER,
            "ordinary": ORDINARY, "foreign_user": FOREIGN_USER, "hash": password_hash,
            "dept_a": DEPT_A, "dept_b": DEPT_B, "personal": PERSONAL,
            "department": DEPARTMENT, "project": PROJECT, "private": PRIVATE,
            "foreign_space": FOREIGN_SPACE,
        },
    )


async def database_cleanup() -> None:
    await execute_sql(
        (
            "DROP TRIGGER IF EXISTS trg_task7_reject_preference ON user_preferences",
            "DROP FUNCTION IF EXISTS task7_reject_preference()",
            "DELETE FROM organizations WHERE id IN (:org_a,:org_b)",
        ),
        {"org_a": ORG_A, "org_b": ORG_B},
    )


async def preference(user_id: UUID) -> tuple[int, UUID | None]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            row = (await connection.execute(
                text("SELECT count(*),max(current_space_id::text) FROM user_preferences WHERE user_id=:user_id"),
                {"user_id": user_id},
            )).one()
            return int(row[0]), UUID(row[1]) if row[1] else None
    finally:
        await engine.dispose()


async def mutation_counts() -> tuple[int, int]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            row = (await connection.execute(text(
                "SELECT (SELECT count(*) FROM spaces WHERE organization_id=:org),"
                "(SELECT count(*) FROM space_memberships sm JOIN spaces s ON s.id=sm.space_id "
                "WHERE s.organization_id=:org)"
            ), {"org": ORG_A})).one()
            return int(row[0]), int(row[1])
    finally:
        await engine.dispose()


@pytest.fixture
def client() -> Iterator[TestClient]:
    asyncio.run(database_setup())
    try:
        with TestClient(create_app(), raise_server_exceptions=False) as active_client:
            yield active_client
    finally:
        asyncio.run(database_cleanup())


def login(client: TestClient, email: str) -> None:
    client.cookies.clear()
    response = client.post(
        "/api/v2/auth/login", json={"username": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
