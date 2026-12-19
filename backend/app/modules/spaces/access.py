"""空间访问与权限的事务快照。"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.organizations.models import (
    DepartmentMembership, DepartmentRoleBinding, RolePermission, UserRoleBinding,
)
from app.modules.organizations.repository import OrganizationRepository
from app.modules.spaces.models import SpaceRole
from app.modules.spaces.models import Space, SpaceMembership
from app.modules.spaces.permissions import PermissionCode
from app.modules.spaces.repository import SpaceRepository


@dataclass(frozen=True, slots=True)
class SpaceAccessSnapshot:
    role: SpaceRole
    permissions: frozenset[PermissionCode]

    @property
    def can_manage(self) -> bool:
        return self.role is SpaceRole.MANAGER or PermissionCode.SPACE_MANAGE in self.permissions


async def lock_space_access(
    session: AsyncSession, organization_id: UUID, user_id: UUID, space_id: UUID
) -> SpaceAccessSnapshot | None:
    direct_membership = await session.scalar(
        select(SpaceMembership.id).where(
            SpaceMembership.space_id == space_id,
            SpaceMembership.user_id == user_id,
        ).with_for_update(key_share=True)
    )
    department_membership = await session.scalar(
        select(DepartmentMembership.id)
        .join(Space, Space.department_id == DepartmentMembership.department_id)
        .where(
            Space.id == space_id,
            Space.organization_id == organization_id,
            DepartmentMembership.user_id == user_id,
        )
        .with_for_update(key_share=True)
    )
    if direct_membership is None and department_membership is None:
        return None
    space = await SpaceRepository(session).authorized_space(
        organization_id, user_id, space_id
    )
    if space is None:
        return None
    for statement in (
        select(UserRoleBinding.id).where(UserRoleBinding.user_id == user_id),
        select(DepartmentMembership.id).where(DepartmentMembership.user_id == user_id),
        select(DepartmentRoleBinding.id).join(
            DepartmentMembership,
            DepartmentMembership.department_id == DepartmentRoleBinding.department_id,
        ).where(DepartmentMembership.user_id == user_id),
        select(RolePermission.id).join(
            UserRoleBinding, UserRoleBinding.role_id == RolePermission.role_id,
        ).where(UserRoleBinding.user_id == user_id),
        select(RolePermission.id).join(
            DepartmentRoleBinding,
            DepartmentRoleBinding.role_id == RolePermission.role_id,
        ).join(
            DepartmentMembership,
            DepartmentMembership.department_id == DepartmentRoleBinding.department_id,
        ).where(DepartmentMembership.user_id == user_id),
    ):
        await session.scalars(statement.with_for_update(key_share=True))
    codes = await OrganizationRepository(session).permission_codes_for_user(
        organization_id, user_id
    )
    return SpaceAccessSnapshot(
        role=space.role,
        permissions=frozenset(PermissionCode(code) for code in codes),
    )


__all__ = ["SpaceAccessSnapshot", "lock_space_access"]
