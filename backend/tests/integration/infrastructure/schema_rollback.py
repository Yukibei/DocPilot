"""数据库迁移逐级回滚与恢复验证。"""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from sqlalchemy import inspect

from app.core.config.database import DatabaseSettings
from app.infrastructure.database.session import create_database_engine


def _run(root: Path, script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", script, "--yes"] if "rollback" in script else ["bash", script],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


async def _columns(database_url: str, table: str) -> set[str]:
    engine = create_database_engine(DatabaseSettings(database_url=database_url))
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(
                lambda sync: {item["name"] for item in inspect(sync).get_columns(table)}
            )
    finally:
        await engine.dispose()


async def _tables(database_url: str) -> set[str]:
    engine = create_database_engine(DatabaseSettings(database_url=database_url))
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(
                lambda sync: set(inspect(sync).get_table_names())
            )
    finally:
        await engine.dispose()


async def _task_default_and_indexes(database_url: str) -> tuple[str, set[str]]:
    engine = create_database_engine(DatabaseSettings(database_url=database_url))
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(
                lambda sync: (
                    str(next(
                        item["default"] for item in inspect(sync).get_columns("tasks")
                        if item["name"] == "status"
                    )),
                    {item["name"] for item in inspect(sync).get_indexes("task_outbox")},
                )
            )
    finally:
        await engine.dispose()


async def _preference_snapshot(database_url: str) -> tuple[set[str], set[str], str]:
    engine = create_database_engine(DatabaseSettings(database_url=database_url))
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(
                lambda sync: (
                    set(inspect(sync).get_table_names()),
                    {item["name"] for item in inspect(sync).get_columns("spaces")},
                    "".join(
                        item["sqltext"]
                        for item in inspect(sync).get_check_constraints("space_memberships")
                    ),
                )
            )
    finally:
        await engine.dispose()


def verify_rollback_chain(
    database_url: str, root: Path, business_tables: set[str]
) -> None:
    rollback = "scripts/backend/db/rollback-one.sh"
    migrate = "scripts/backend/db/migrate.sh"
    tender_tables = {table for table in business_tables if table.startswith("tender_")}
    activity_tables = {"tender_task_events", "tender_messages"}
    processing_tables = tender_tables - activity_tables
    try:
        activity = _run(root, rollback)
        assert activity.returncode == 0, activity.stdout + activity.stderr
        after_activity = asyncio.run(_tables(database_url))
        assert not (after_activity & activity_tables)
        assert processing_tables <= after_activity

        tenders = _run(root, rollback)
        assert tenders.returncode == 0, tenders.stdout + tenders.stderr
        after_tenders = asyncio.run(_tables(database_url))
        assert not (after_tenders & tender_tables)
        assert "approval_requests" in after_tenders

        approvals = _run(root, rollback)
        assert approvals.returncode == 0, approvals.stdout + approvals.stderr
        assert "approval_requests" not in asyncio.run(_tables(database_url))

        permission_catalog = _run(root, rollback)
        assert permission_catalog.returncode == 0, (
            permission_catalog.stdout + permission_catalog.stderr
        )
        assert "execution_generation" in asyncio.run(
            _columns(database_url, "tasks")
        )

        dashboard = _run(root, rollback)
        assert dashboard.returncode == 0, dashboard.stdout + dashboard.stderr
        _, dashboard_indexes = asyncio.run(_task_default_and_indexes(database_url))
        assert "ix_tasks_dashboard_active" not in dashboard_indexes

        contract = _run(root, rollback)
        assert contract.returncode == 0, contract.stdout + contract.stderr
        assert "execution_generation" not in asyncio.run(_columns(database_url, "tasks"))

        error_code = _run(root, rollback)
        assert error_code.returncode == 0, error_code.stdout + error_code.stderr
        assert "error_code" not in asyncio.run(_columns(database_url, "tasks"))

        reliability = _run(root, rollback)
        assert reliability.returncode == 0, reliability.stdout + reliability.stderr
        default, indexes = asyncio.run(_task_default_and_indexes(database_url))
        assert "pending" in default
        assert "uq_task_outbox_pending_task" not in indexes

        tasks = _run(root, rollback)
        assert tasks.returncode == 0, tasks.stdout + tasks.stderr
        assert "stage" not in asyncio.run(_columns(database_url, "tasks"))

        idempotency = _run(root, rollback)
        assert idempotency.returncode == 0, idempotency.stdout + idempotency.stderr
        assert not {"organization_id", "created_by_user_id", "idempotency_key"} & asyncio.run(
            _columns(database_url, "documents")
        )

        metadata = _run(root, rollback)
        assert metadata.returncode == 0, metadata.stdout + metadata.stderr
        assert not {"original_filename", "content_type", "size_bytes", "sha256"} & asyncio.run(
            _columns(database_url, "document_versions")
        )

        ownership = _run(root, rollback)
        assert ownership.returncode == 0, ownership.stdout + ownership.stderr
        space_columns = asyncio.run(_columns(database_url, "spaces"))
        assert "kind" in space_columns
        assert not {"owner_user_id", "department_id"} & space_columns

        preferences = _run(root, rollback)
        assert preferences.returncode == 0, preferences.stdout + preferences.stderr
        tables, space_columns, membership_check = asyncio.run(
            _preference_snapshot(database_url)
        )
        assert tables == (
            business_tables - tender_tables - {"approval_requests", "user_preferences"}
        ) | {"alembic_version"}
        assert "kind" not in space_columns
        assert "admin" in membership_check and "manager" not in membership_check

        identity = _run(root, rollback)
        assert identity.returncode == 0, identity.stdout + identity.stderr
        assert "password_hash" not in asyncio.run(_columns(database_url, "users"))

        foundation = _run(root, rollback)
        assert foundation.returncode == 0, foundation.stdout + foundation.stderr
        assert not (asyncio.run(_tables(database_url)) & business_tables)
    finally:
        restored = _run(root, migrate)
    assert restored.returncode == 0, restored.stdout + restored.stderr
    assert asyncio.run(_tables(database_url)) == business_tables | {"alembic_version"}
