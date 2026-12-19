"""空间访问、管理与当前空间偏好业务服务。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.modules.spaces.models import SpaceKind, SpaceRole
from app.modules.spaces.repository import AuthorizedSpace, SpaceRepository


class SpaceService:
    def __init__(self, repository: SpaceRepository) -> None:
        self._repository = repository

    async def list_spaces(
        self, organization_id: UUID, user_id: UUID
    ) -> list[AuthorizedSpace]:
        return await self._repository.authorized_spaces(organization_id, user_id)

    async def get_space(
        self, organization_id: UUID, user_id: UUID, space_id: UUID
    ) -> AuthorizedSpace:
        space = await self._repository.authorized_space(
            organization_id, user_id, space_id
        )
        if space is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "空间不存在")
        return space

    async def require_tenant_space(self, organization_id: UUID, space_id: UUID) -> None:
        if await self._repository.tenant_space(organization_id, space_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "空间不存在")

    async def create_space(
        self,
        organization_id: UUID,
        user_id: UUID,
        name: str,
        kind: SpaceKind,
        owner_user_id: UUID | None,
        department_id: UUID | None,
    ) -> AuthorizedSpace:
        if owner_user_id is not None and await self._repository.tenant_user(
            organization_id, owner_user_id
        ) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "所有者不存在")
        if department_id is not None and await self._repository.tenant_department(
            organization_id, department_id
        ) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "部门不存在")
        try:
            return await self._repository.create_space(
                organization_id,
                user_id,
                name,
                kind,
                owner_user_id,
                department_id,
            )
        except IntegrityError as exc:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "空间名称或归属已存在"
            ) from exc

    async def is_manager(self, space_id: UUID, user_id: UUID) -> bool:
        return await self._repository.is_manager(space_id, user_id)

    async def upsert_member(
        self,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        role: SpaceRole,
    ) -> None:
        space = await self._repository.tenant_space(
            organization_id, space_id, lock=True
        )
        if space is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "空间不存在")
        if await self._repository.tenant_user(organization_id, user_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "用户不存在")
        if space.kind == SpaceKind.PERSONAL:
            if user_id != space.owner_user_id or role is not SpaceRole.MANAGER:
                raise HTTPException(
                    status.HTTP_409_CONFLICT, "个人空间仅允许所有者担任经理"
                )
        if (
            space.kind == SpaceKind.DEPARTMENT
            and space.department_id is not None
            and not await self._repository.department_has_user(
                space.department_id, user_id
            )
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "用户不属于空间绑定部门")
        current_role = await self._repository.membership_role(space_id, user_id)
        if (
            current_role is SpaceRole.MANAGER
            and role is not SpaceRole.MANAGER
            and await self._repository.manager_count(space_id) <= 1
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "不能降级最后一个空间经理")
        await self._repository.upsert_member(space_id, user_id, role)

    async def update_current_space(
        self, organization_id: UUID, user_id: UUID, space_id: UUID
    ) -> UUID:
        if not await self._repository.set_current_space_if_authorized(
            organization_id, user_id, space_id
        ):
            await self.require_tenant_space(organization_id, space_id)
            raise HTTPException(status.HTTP_403_FORBIDDEN, "无权访问目标空间")
        return space_id


__all__ = ["SpaceService"]
