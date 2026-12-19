"""异步数据库引擎与会话依赖。"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from fastapi import FastAPI

from app.core.config.database import DatabaseSettings
from app.infrastructure.database.types import (
    DatabaseSessionFactory,
    DatabaseSessionIterator,
)


def create_database_engine(settings: DatabaseSettings) -> AsyncEngine:
    """由应用组合根创建引擎，领域层不得直接调用。"""
    return create_async_engine(
        settings.database_url,
        echo=settings.database_echo,
        pool_pre_ping=True,
    )


def create_session_factory(engine: AsyncEngine) -> DatabaseSessionFactory:
    """创建事务边界使用的异步会话工厂。"""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_database_session(
    session_factory: DatabaseSessionFactory,
) -> DatabaseSessionIterator:
    """向应用服务注入短生命周期会话。"""
    async with session_factory() as session:
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise


async def startup_database(app: FastAPI) -> None:
    """在应用生命周期内创建数据库资源。"""
    from app.config import settings

    engine = create_database_engine(settings)
    app.state.database_engine = engine
    app.state.database_session_factory = create_session_factory(engine)


async def shutdown_database(app: FastAPI) -> None:
    """关闭应用拥有的数据库引擎。"""
    engine = app.state.database_engine
    await engine.dispose()
    del app.state.database_session_factory
    del app.state.database_engine


__all__ = [
    "create_database_engine",
    "create_session_factory",
    "get_database_session",
    "shutdown_database",
    "startup_database",
]
