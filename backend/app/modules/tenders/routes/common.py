"""招标路由共享鉴权与可见性检查。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode, ensure_permission
from app.modules.spaces.repository import SpaceRepository
from app.modules.tenders.persistence.project_repository import TenderProjectRepository
from app.modules.tenders.services.project_service import TenderProjectService


async def authorize(
    space_id: UUID,
    user: CurrentUser,
    session: AsyncSession,
    permission: PermissionCode,
) -> None:
    if await SpaceRepository(session).authorized_space(
        user.organization_id, user.id, space_id
    ) is None:
        raise HTTPException(404, "空间不存在")
    await ensure_permission(permission, user, session)


async def ensure_visible_project(
    organization_id: UUID,
    space_id: UUID,
    project_id: UUID,
    session: AsyncSession,
) -> None:
    await TenderProjectService(TenderProjectRepository(session)).get(
        organization_id, space_id, project_id
    )


__all__ = ["authorize", "ensure_visible_project"]
