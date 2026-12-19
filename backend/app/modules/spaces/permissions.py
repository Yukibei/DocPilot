"""固定权限码、权限聚合与 FastAPI 授权依赖。"""
from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser


class PermissionCode(StrEnum):
    DOCUMENT_VIEW = "document.view"
    DOCUMENT_DOWNLOAD = "document.download"
    DOCUMENT_EDIT = "document.edit"
    DOCUMENT_AI_EDIT = "document.ai_edit"
    DOCUMENT_SHARE = "document.share"
    APPROVAL_SUBMIT = "approval.submit"
    APPROVAL_REVIEW = "approval.review"
    SPACE_MANAGE = "space.manage"


async def permissions_for_user(user: CurrentUser, session: AsyncSession) -> frozenset[PermissionCode]:
    from app.modules.organizations.repository import OrganizationRepository

    codes = await OrganizationRepository(session).permission_codes_for_user(
        user.organization_id, user.id
    )
    return frozenset(PermissionCode(code) for code in codes)


async def ensure_permission(
    permission: PermissionCode, user: CurrentUser, session: AsyncSession
) -> None:
    if permission not in await permissions_for_user(user, session):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")


def require_permission(permission: PermissionCode):
    async def dependency(
        user: Annotated[CurrentUser, Depends(get_current_user)],
        session: Annotated[AsyncSession, Depends(get_identity_session)],
    ) -> CurrentUser:
        await ensure_permission(permission, user, session)
        return user

    return dependency


__all__ = ["PermissionCode", "ensure_permission", "permissions_for_user", "require_permission"]
