"""审批请求表的真实 PostgreSQL 结构契约。"""
from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import inspect

from app.core.config.database import DatabaseSettings
from app.infrastructure.database.session import create_database_engine

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)


async def _approval_schema() -> tuple[set[str], set[tuple[str, str]], set[str], set[str]]:
    engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(lambda sync: (
                {column["name"] for column in inspect(sync).get_columns("approval_requests")},
                {
                    (foreign_key["constrained_columns"][0], foreign_key["referred_table"])
                    for foreign_key in inspect(sync).get_foreign_keys("approval_requests")
                },
                {index["name"] for index in inspect(sync).get_indexes("approval_requests")},
                {
                    str(check["sqltext"])
                    for check in inspect(sync).get_check_constraints("approval_requests")
                },
            ))
    finally:
        await engine.dispose()


def test_approval_table_has_tenant_links_state_and_queue_indexes() -> None:
    columns, foreign_keys, indexes, checks = asyncio.run(_approval_schema())
    assert columns >= {
        "id", "organization_id", "space_id", "document_id", "document_version_id",
        "submitted_by_user_id", "reviewed_by_user_id", "status", "comment",
        "submitted_at", "decided_at", "created_at", "updated_at",
    }
    assert foreign_keys >= {
        ("organization_id", "organizations"), ("space_id", "spaces"),
        ("document_id", "documents"), ("document_version_id", "document_versions"),
        ("submitted_by_user_id", "users"), ("reviewed_by_user_id", "users"),
    }
    assert indexes >= {"ix_approval_requests_queue", "uq_approval_requests_pending_version"}
    assert any(all(token in check for token in ("pending", "approved", "rejected")) for check in checks)
