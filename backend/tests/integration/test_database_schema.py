"""27 张企业业务表及任务事务基础的真实 PostgreSQL 测试。"""
from __future__ import annotations

import asyncio
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.engine import Connection
from sqlalchemy.engine.interfaces import (
    ReflectedIndex,
    ReflectedUniqueConstraint,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.database import DatabaseSettings
from app.infrastructure.database.session import (
    create_database_engine,
    create_session_factory,
)
from app.modules.spaces.permissions import PermissionCode
from tests.integration.infrastructure.schema_contract import (
    BUSINESS_TABLES,
    EXPECTED_CHECK_TOKENS,
    EXPECTED_FOREIGN_KEYS,
    EXPECTED_INDEXES,
    EXPECTED_UNIQUES,
    IMMUTABLE_TABLES,
    REQUIRED_COLUMNS,
    SchemaSnapshot,
)
from tests.integration.infrastructure.schema_rollback import verify_rollback_chain


def _database_url() -> str:
    if os.environ.get("RUN_INFRA_INTEGRATION") != "1":
        pytest.skip("仅在真实基础设施集成检查中运行")
    return os.environ["DATABASE_URL"]


def _collect_schema(connection: Connection) -> SchemaSnapshot:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    return {
        "tables": tables,
        "columns": {t: {c["name"]: c for c in inspector.get_columns(t)} for t in BUSINESS_TABLES},
        "primary_keys": {t: inspector.get_pk_constraint(t) for t in BUSINESS_TABLES},
        "foreign_keys": {t: inspector.get_foreign_keys(t) for t in BUSINESS_TABLES},
        "uniques": {t: inspector.get_unique_constraints(t) for t in BUSINESS_TABLES},
        "indexes": {t: inspector.get_indexes(t) for t in BUSINESS_TABLES},
        "checks": {t: inspector.get_check_constraints(t) for t in BUSINESS_TABLES},
    }


async def _inspect_schema() -> SchemaSnapshot:
    engine = create_database_engine(DatabaseSettings(database_url=_database_url()))
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(_collect_schema)
    finally:
        await engine.dispose()


async def _inspect_business_table_names() -> set[str]:
    engine = create_database_engine(DatabaseSettings(database_url=_database_url()))
    try:
        async with engine.connect() as connection:
            tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
            return tables & BUSINESS_TABLES
    finally:
        await engine.dispose()


def _column_sets(items: list[ReflectedUniqueConstraint] | list[ReflectedIndex]) -> set[tuple[str, ...]]:
    return {tuple(item["column_names"]) for item in items if item["column_names"]}


def test_schema_has_exact_business_tables_primary_keys_and_timestamps() -> None:
    schema = asyncio.run(_inspect_schema())
    assert schema["tables"] == BUSINESS_TABLES | {"alembic_version"}
    for table in BUSINESS_TABLES:
        columns = schema["columns"][table]
        assert isinstance(columns["id"]["type"], PostgreSQLUUID)
        assert columns["id"]["nullable"] is False
        assert "gen_random_uuid" in str(columns["id"]["default"])
        assert schema["primary_keys"][table]["constrained_columns"] == ["id"]
        assert columns["created_at"]["nullable"] is False
        assert "now()" in str(columns["created_at"]["default"])
        assert ("updated_at" in columns) is (table not in IMMUTABLE_TABLES)
        if table not in IMMUTABLE_TABLES:
            assert columns["updated_at"]["nullable"] is False
            assert "now()" in str(columns["updated_at"]["default"])
    for table, required in REQUIRED_COLUMNS.items():
        assert set(schema["columns"][table]) >= required


def test_schema_has_expected_foreign_keys_uniques_indexes_and_checks() -> None:
    schema = asyncio.run(_inspect_schema())
    actual_foreign_keys = {
        (table, fk["constrained_columns"][0]): (
            fk["referred_table"], fk.get("options", {}).get("ondelete")
        )
        for table, keys in schema["foreign_keys"].items() for fk in keys
    }
    assert actual_foreign_keys == EXPECTED_FOREIGN_KEYS
    for table, expected in EXPECTED_UNIQUES.items():
        assert _column_sets(schema["uniques"][table]) == expected
    for table, expected in EXPECTED_INDEXES.items():
        assert _column_sets(schema["indexes"][table]) >= expected
    partial_space_indexes = {
        item["name"]: item for item in schema["indexes"]["spaces"] if item["unique"]
    }
    assert set(partial_space_indexes) >= {
        "uq_spaces_personal_owner", "uq_spaces_department_binding"
    }
    assert all(
        partial_space_indexes[name].get("dialect_options", {}).get("postgresql_where")
        for name in ("uq_spaces_personal_owner", "uq_spaces_department_binding")
    )
    for table, tokens in EXPECTED_CHECK_TOKENS.items():
        expression = "".join(
            "".join(item["sqltext"].lower().split())
            for item in schema["checks"][table]
        )
        assert all(token in expression for token in tokens)


async def _insert_task_pair(session: AsyncSession, organization_id: UUID, task_id: UUID, event_id: UUID) -> None:
    await session.execute(text("INSERT INTO organizations (id,name,slug) VALUES (:id,'事务组织',:slug)"), {"id": organization_id, "slug": f"tx-{organization_id}"})
    await session.execute(text("INSERT INTO tasks (id,organization_id,task_type) VALUES (:id,:organization_id,'schema-test')"), {"id": task_id, "organization_id": organization_id})
    await session.execute(text("INSERT INTO task_outbox (id,task_id,event_type) VALUES (:id,:task_id,'task.created')"), {"id": event_id, "task_id": task_id})


async def _counts(session: AsyncSession, task_id: UUID, event_id: UUID) -> tuple[int, int]:
    tasks = await session.scalar(text("SELECT count(*) FROM tasks WHERE id=:id"), {"id": task_id})
    events = await session.scalar(text("SELECT count(*) FROM task_outbox WHERE id=:id"), {"id": event_id})
    return int(tasks or 0), int(events or 0)


async def _verify_transaction(*, commit: bool) -> None:
    engine = create_database_engine(DatabaseSettings(database_url=_database_url()))
    factory = create_session_factory(engine)
    organization_id, task_id, event_id = uuid4(), uuid4(), uuid4()
    try:
        async with factory() as session:
            transaction = await session.begin()
            await _insert_task_pair(session, organization_id, task_id, event_id)
            if commit:
                await transaction.commit()
            else:
                await transaction.rollback()
        async with factory() as session:
            assert await _counts(session, task_id, event_id) == ((1, 1) if commit else (0, 0))
            if commit:
                await session.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": organization_id})
                await session.commit()
    finally:
        await engine.dispose()


def test_task_and_outbox_rollback_leaves_neither_record() -> None:
    asyncio.run(_verify_transaction(commit=False))


def test_task_and_outbox_commit_persists_both_records() -> None:
    asyncio.run(_verify_transaction(commit=True))


async def _verify_updated_at_refreshes() -> None:
    engine = create_database_engine(DatabaseSettings(database_url=_database_url()))
    organization_id = uuid4()
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO organizations (id,name,slug) VALUES (:id,'更新时间组织',:slug)"),
                {"id": organization_id, "slug": f"updated-{organization_id}"},
            )
        async with engine.connect() as connection:
            before = await connection.scalar(text("SELECT updated_at FROM organizations WHERE id=:id"), {"id": organization_id})
        await asyncio.sleep(0.02)
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE organizations SET name='已更新组织' WHERE id=:id"), {"id": organization_id})
        async with engine.begin() as connection:
            after = await connection.scalar(text("SELECT updated_at FROM organizations WHERE id=:id"), {"id": organization_id})
            await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": organization_id})
        assert before is not None and after is not None and after > before
    finally:
        await engine.dispose()


def test_database_trigger_refreshes_updated_at_after_sql_update() -> None:
    asyncio.run(_verify_updated_at_refreshes())


async def _permission_codes() -> set[str]:
    engine = create_database_engine(DatabaseSettings(database_url=_database_url()))
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(text("SELECT code FROM permissions"))
            return {str(row.code) for row in rows}
    finally:
        await engine.dispose()


def test_migrations_seed_complete_permission_catalog() -> None:
    assert asyncio.run(_permission_codes()) >= {
        permission.value for permission in PermissionCode
    }


def test_safe_rollback_removes_business_tables_and_migrate_restores_them() -> None:
    from pathlib import Path

    verify_rollback_chain(
        _database_url(), Path(__file__).resolve().parents[3], BUSINESS_TABLES
    )
