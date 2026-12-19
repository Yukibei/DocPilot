"""身份模块的数据库与当前用户依赖。"""
from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.infrastructure.database.session import get_database_session
from app.infrastructure.database.types import DatabaseSessionFactory
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import CurrentUser
from app.modules.identity.service import IdentityService

async def get_identity_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory: DatabaseSessionFactory = request.app.state.database_session_factory
    dependency = get_database_session(factory)
    session = await anext(dependency)
    try:
        yield session
        await session.commit()
    except BaseException as exc:
        await dependency.athrow(exc)
        raise
    finally:
        await dependency.aclose()


def get_identity_service(
    session: AsyncSession = Depends(get_identity_session),
) -> IdentityService:
    return IdentityService(
        IdentityRepository(session), settings.auth_session_ttl_seconds
    )


async def get_current_user(
    token: str | None = Cookie(default=None, alias=settings.auth_session_cookie_name),
    service: IdentityService = Depends(get_identity_service),
) -> CurrentUser:
    user = await service.get_current_user(token)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "未登录或会话已失效")
    return user


__all__ = [
    "get_current_user",
    "get_identity_service",
    "get_identity_session",
]
