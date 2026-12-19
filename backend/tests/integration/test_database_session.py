"""数据库会话依赖的异常清理测试。"""
from __future__ import annotations

import asyncio
from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.base import Base, UUIDPrimaryKeyMixin, UpdatedAtMixin
from app.infrastructure.database.session import get_database_session
from app.infrastructure.database.types import DatabaseSessionFactory


class TrackingSession(AsyncSession):
    rolled_back: bool = False
    closed: bool = False

    async def rollback(self) -> None:
        self.rolled_back = True
        await super().rollback()

    async def close(self) -> None:
        self.closed = True
        await super().close()


class TrackingFactory:
    session: TrackingSession

    def __init__(self) -> None:
        self.session = TrackingSession()

    def __call__(self) -> TrackingSession:
        return self.session


class ExampleMutableModel(UUIDPrimaryKeyMixin, UpdatedAtMixin, Base):
    __tablename__ = "quality_example_model"


async def _verify_exception_cleanup() -> None:
    factory = TrackingFactory()
    dependency = get_database_session(cast(DatabaseSessionFactory, factory))
    yielded = await anext(dependency)
    assert yielded is factory.session

    with pytest.raises(RuntimeError, match="事务失败"):
        await dependency.athrow(RuntimeError("事务失败"))

    assert factory.session.rolled_back is True
    assert factory.session.closed is True


def test_session_dependency_rolls_back_and_closes_after_exception() -> None:
    asyncio.run(_verify_exception_cleanup())


def test_base_defaults_match_database_generated_values() -> None:
    identifier = ExampleMutableModel.__table__.c.id
    updated_at = ExampleMutableModel.__table__.c.updated_at
    assert identifier.server_default is not None
    assert "gen_random_uuid" in str(identifier.server_default.arg)
    assert updated_at.server_default is not None
    assert updated_at.server_onupdate is not None
