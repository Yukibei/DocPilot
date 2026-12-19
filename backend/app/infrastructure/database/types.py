"""数据库基础设施强类型别名。"""
from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TypeAlias

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

DatabaseSession: TypeAlias = AsyncSession
DatabaseSessionFactory: TypeAlias = async_sessionmaker[AsyncSession]
DatabaseSessionIterator: TypeAlias = AsyncIterator[AsyncSession]

__all__ = [
    "DatabaseSession",
    "DatabaseSessionFactory",
    "DatabaseSessionIterator",
]
