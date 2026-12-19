"""空间与当前空间偏好 HTTP 路由。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import (
    PermissionCode,
    permissions_for_user,
    require_permission,
)
from app.modules.spaces.repository import AuthorizedSpace, SpaceRepository
from app.modules.spaces.schemas import (
    CurrentSpaceResponse,
    CurrentSpaceUpdate,
    SpaceCreate,
    SpaceMemberUpsert,
    SpaceResponse,
)
from app.modules.spaces.service import SpaceService

router = APIRouter(tags=["spaces"])


def get_service(
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> SpaceService:
    return SpaceService(SpaceRepository(session))


Service = Annotated[SpaceService, Depends(get_service)]
CurrentUserDependency = Annotated[CurrentUser, Depends(get_current_user)]
ManagerUser = Annotated[
    CurrentUser,
    Depends(require_permission(PermissionCode.SPACE_MANAGE)),
]


async def tenant_space_user(
    space_id: UUID,
    user: CurrentUserDependency,
    service: Service,
) -> CurrentUser:
    await service.require_tenant_space(user.organization_id, space_id)
    return user


TenantSpaceUser = Annotated[CurrentUser, Depends(tenant_space_user)]


async def managed_space_user(
    space_id: UUID,
    user: TenantSpaceUser,
    service: Service,
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> CurrentUser:
    if await service.is_manager(space_id, user.id):
        return user
    if PermissionCode.SPACE_MANAGE in await permissions_for_user(user, session):
        return user
    raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")


ManagedSpaceUser = Annotated[CurrentUser, Depends(managed_space_user)]


@router.get("/spaces", response_model=list[SpaceResponse])
async def list_spaces(
    user: CurrentUserDependency, service: Service
) -> list[AuthorizedSpace]:
    return await service.list_spaces(user.organization_id, user.id)


@router.get("/spaces/{space_id}", response_model=SpaceResponse)
async def get_space(
    space_id: UUID, user: CurrentUserDependency, service: Service
) -> AuthorizedSpace:
    return await service.get_space(user.organization_id, user.id, space_id)


@router.post("/spaces", response_model=SpaceResponse, status_code=201)
async def create_space(
    request: SpaceCreate, user: ManagerUser, service: Service
) -> AuthorizedSpace:
    return await service.create_space(
        user.organization_id,
        user.id,
        request.name,
        request.kind,
        request.owner_user_id,
        request.department_id,
    )


@router.post("/spaces/{space_id}/members", status_code=status.HTTP_204_NO_CONTENT)
async def upsert_member(
    space_id: UUID,
    request: SpaceMemberUpsert,
    user: ManagedSpaceUser,
    service: Service,
) -> Response:
    await service.upsert_member(
        user.organization_id, space_id, request.user_id, request.role
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/users/me/preferences/current-space",
    response_model=CurrentSpaceResponse,
)
async def update_current_space(
    request: CurrentSpaceUpdate,
    user: CurrentUserDependency,
    service: Service,
) -> CurrentSpaceResponse:
    space_id = await service.update_current_space(
        user.organization_id, user.id, request.space_id
    )
    return CurrentSpaceResponse(current_space_id=space_id)


__all__ = ["router"]
