"""内置账号登录与会话生命周期服务。"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import CurrentUser
from app.modules.identity.security import (
    generate_session_token,
    hash_session_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)


class InvalidCredentialsError(Exception):
    """用户名、密码或用户状态不允许登录。"""


class IdentityService:
    def __init__(self, repository: IdentityRepository, session_ttl_seconds: int) -> None:
        self._repository = repository
        self._session_ttl = timedelta(seconds=session_ttl_seconds)

    async def login(
        self, *, username: str, password: str, previous_token: str | None
    ) -> tuple[CurrentUser, str]:
        user = await self._repository.find_user_by_username(username)
        password_hash = user.password_hash if user is not None else None
        valid = verify_password(password_hash, password)
        if user is None or user.status != "active" or not valid:
            raise InvalidCredentialsError

        now = datetime.now(UTC)
        if previous_token:
            consumed = await self._repository.consume_session(
                token_hash=hash_session_token(previous_token), now=now
            )
            if not consumed:
                raise InvalidCredentialsError
        if password_hash and password_needs_rehash(password_hash):
            await self._repository.update_password_hash(user, hash_password(password))
        token = generate_session_token()
        await self._repository.create_session(
            user=user,
            token_hash=hash_session_token(token),
            expires_at=now + self._session_ttl,
        )
        return CurrentUser.model_validate(user), token

    async def get_current_user(self, token: str | None) -> CurrentUser | None:
        if not token:
            return None
        user = await self._repository.find_active_user_by_token(
            token_hash=hash_session_token(token), now=datetime.now(UTC)
        )
        return CurrentUser.model_validate(user) if user else None

    async def logout(self, token: str | None) -> None:
        if token:
            await self._repository.revoke_token(
                token_hash=hash_session_token(token), now=datetime.now(UTC)
            )


__all__ = ["IdentityService", "InvalidCredentialsError"]
