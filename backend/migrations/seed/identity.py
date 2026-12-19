"""显式创建或更新开发环境初始管理员。"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.logging import configure_logging
from app.modules.identity.security import hash_password
from app.modules.spaces.permissions import PermissionCode

_LOG = logging.getLogger(__name__)


def _required(value: str | None, name: str) -> str:
    normalized = (value or "").strip()
    if not normalized:
        raise ValueError(f"必须提供 {name}")
    return normalized


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="创建 DocPilot 初始管理员")
    parser.add_argument("--admin-email", default=os.getenv("DOCPILOT_ADMIN_EMAIL"))
    parser.add_argument(
        "--admin-display-name",
        default=os.getenv("DOCPILOT_ADMIN_DISPLAY_NAME", "系统管理员"),
    )
    parser.add_argument(
        "--organization-name",
        default=os.getenv("DOCPILOT_ORGANIZATION_NAME", "DocPilot"),
    )
    parser.add_argument(
        "--organization-slug",
        default=os.getenv("DOCPILOT_ORGANIZATION_SLUG", "docpilot"),
    )
    parser.add_argument(
        "--project-space-name",
        default=os.getenv("DOCPILOT_PROJECT_SPACE_NAME", "招标文件项目组"),
    )
    return parser.parse_args()


async def seed_identity(args: argparse.Namespace) -> None:
    database_url = _required(os.getenv("DATABASE_URL"), "DATABASE_URL")
    email = _required(args.admin_email, "DOCPILOT_ADMIN_EMAIL/--admin-email").lower()
    password = os.getenv("DOCPILOT_ADMIN_PASSWORD")
    if not password:
        password = sys.stdin.readline().rstrip("\r\n")
    password = _required(password, "DOCPILOT_ADMIN_PASSWORD 或标准输入")
    if len(password) < 12:
        raise ValueError("初始管理员密码至少需要 12 个字符")
    password_hash = hash_password(password)
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            organization_id = await connection.scalar(
                text(
                    "INSERT INTO organizations (name, slug) VALUES (:name, :slug) "
                    "ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name "
                    "RETURNING id"
                ),
                {"name": args.organization_name, "slug": args.organization_slug},
            )
            user_id = await connection.scalar(
                text(
                    "INSERT INTO users "
                    "(organization_id, email, display_name, status, password_hash) "
                    "VALUES (:organization_id, :email, :display_name, 'active', :password_hash) "
                    "ON CONFLICT (organization_id, email) DO UPDATE SET "
                    "display_name = EXCLUDED.display_name, status = 'active', "
                    "password_hash = EXCLUDED.password_hash RETURNING id"
                ),
                {
                    "organization_id": organization_id,
                    "email": email,
                    "display_name": args.admin_display_name,
                    "password_hash": password_hash,
                },
            )
            await connection.execute(
                text(
                    "UPDATE auth_sessions SET revoked_at = now() "
                    "WHERE user_id = :user_id AND revoked_at IS NULL"
                ),
                {"user_id": user_id},
            )
            permission_codes = [permission.value for permission in PermissionCode]
            await connection.execute(
                text(
                    "INSERT INTO permissions (code, description) "
                    "SELECT code, '' FROM unnest(CAST(:codes AS text[])) AS code "
                    "ON CONFLICT (code) DO NOTHING"
                ),
                {"codes": permission_codes},
            )
            role_id = await connection.scalar(
                text(
                    "INSERT INTO roles (organization_id, name, code) "
                    "VALUES (:organization_id, '系统管理员', 'system-admin') "
                    "ON CONFLICT (organization_id, code) DO UPDATE SET "
                    "name = EXCLUDED.name RETURNING id"
                ),
                {"organization_id": organization_id},
            )
            await connection.execute(
                text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT :role_id, id FROM permissions WHERE code = ANY(:codes) "
                    "ON CONFLICT (role_id, permission_id) DO NOTHING"
                ),
                {"role_id": role_id, "codes": permission_codes},
            )
            await connection.execute(
                text(
                    "INSERT INTO user_role_bindings (user_id, role_id) "
                    "VALUES (:user_id, :role_id) "
                    "ON CONFLICT (user_id, role_id) DO NOTHING"
                ),
                {"user_id": user_id, "role_id": role_id},
            )
            space_id = await connection.scalar(
                text(
                    "INSERT INTO spaces (organization_id, name, kind) "
                    "VALUES (:organization_id, :name, 'project') "
                    "ON CONFLICT (organization_id, name) DO UPDATE SET "
                    "kind = 'project' RETURNING id"
                ),
                {
                    "organization_id": organization_id,
                    "name": args.project_space_name,
                },
            )
            await connection.execute(
                text(
                    "INSERT INTO space_memberships (space_id, user_id, access_level) "
                    "VALUES (:space_id, :user_id, 'manager') "
                    "ON CONFLICT (space_id, user_id) DO UPDATE SET "
                    "access_level = 'manager'"
                ),
                {"space_id": space_id, "user_id": user_id},
            )
        _LOG.info("初始管理员已创建或更新：email=%s", email)
    finally:
        await engine.dispose()


def main() -> None:
    configure_logging("migration")
    asyncio.run(seed_identity(_arguments()))


if __name__ == "__main__":
    main()
