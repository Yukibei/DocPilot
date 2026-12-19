"""身份持久化仓储。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.models import AuthSession, User


class IdentityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_user_by_username(self, username: str) -> User | None:
        statement = select(User).where(func.lower(User.email) == username.strip().lower())
        return await self._session.scalar(statement)

    async def create_session(
        self, *, user: User, token_hash: str, expires_at: datetime
    ) -> AuthSession:
        auth_session = AuthSession(
            user_id=user.id, token_hash=token_hash, expires_at=expires_at
        )
        self._session.add(auth_session)
        await self._session.flush()
        return auth_session

    async def find_active_user_by_token(
        self, *, token_hash: str, now: datetime
    ) -> User | None:
        statement = (
            select(User)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                AuthSession.token_hash == token_hash,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
                User.status == "active",
            )
        )
        return await self._session.scalar(statement)

    async def revoke_token(self, *, token_hash: str, now: datetime) -> None:
        await self._session.execute(
            update(AuthSession)
            .where(AuthSession.token_hash == token_hash, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    async def consume_session(self, *, token_hash: str, now: datetime) -> bool:
        result = await self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.token_hash == token_hash,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
            .values(revoked_at=now)
            .returning(AuthSession.id)
        )
        return result.scalar_one_or_none() is not None

    async def update_password_hash(self, user: User, password_hash: str) -> None:
        await self._session.execute(
            update(User).where(User.id == user.id).values(password_hash=password_hash)
        )


__all__ = ["IdentityRepository"]
