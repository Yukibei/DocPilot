"""组织、部门与 RBAC HTTP 路由。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser
from app.modules.organizations.models import Department, Organization
from app.modules.organizations.repository import OrganizationRepository
from app.modules.organizations.schemas import (
    BindingResponse, DepartmentCreate, DepartmentResponse,
    DepartmentRoleBindingCreate, DepartmentTreeNode, EffectivePermissionsResponse,
    MemberBindingCreate, OrganizationResponse, RoleCreate, RoleResponse,
    UserRoleBindingCreate,
)
from app.modules.organizations.service import OrganizationService
from app.modules.spaces.permissions import PermissionCode, ensure_permission, require_permission

router = APIRouter(prefix="/organizations", tags=["organizations"])


def get_service(
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> OrganizationService:
    return OrganizationService(OrganizationRepository(session))


async def tenant_user(
    organization_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[OrganizationService, Depends(get_service)],
) -> CurrentUser:
    await service.get_organization(user.organization_id, organization_id)
    return user


TenantUser = Annotated[CurrentUser, Depends(tenant_user)]
Service = Annotated[OrganizationService, Depends(get_service)]


async def managed_tenant(
    user: TenantUser,
    _: Annotated[
        CurrentUser,
        Depends(require_permission(PermissionCode.SPACE_MANAGE)),
    ],
) -> CurrentUser:
    return user


ManagedTenant = Annotated[CurrentUser, Depends(managed_tenant)]


@router.get("/{organization_id}", response_model=OrganizationResponse)
async def get_organization(
    organization_id: UUID, user: TenantUser, service: Service
) -> Organization:
    return await service.get_organization(user.organization_id, organization_id)


@router.post("/{organization_id}/departments", response_model=DepartmentResponse, status_code=201)
async def create_department(
    organization_id: UUID,
    request: DepartmentCreate,
    _: ManagedTenant,
    service: Service,
) -> Department:
    return await service.create_department(organization_id, request.name, request.parent_id)


@router.get("/{organization_id}/departments/tree", response_model=list[DepartmentTreeNode])
async def department_tree(
    organization_id: UUID, _: TenantUser, service: Service
) -> list[DepartmentTreeNode]:
    return await service.department_tree(organization_id)


@router.post(
    "/{organization_id}/departments/{department_id}/members",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def add_member(
    organization_id: UUID,
    department_id: UUID,
    request: MemberBindingCreate,
    _: ManagedTenant,
    service: Service,
) -> Response:
    await service.add_member(organization_id, department_id, request.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{organization_id}/roles", response_model=RoleResponse, status_code=201)
async def create_role(
    organization_id: UUID, request: RoleCreate, _: ManagedTenant, service: Service
) -> RoleResponse:
    role = await service.create_role(organization_id, request)
    return RoleResponse(id=role.id, name=role.name, code=role.code, permission_codes=request.permission_codes)


@router.post(
    "/{organization_id}/roles/{role_id}/users",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def bind_user_role(
    organization_id: UUID,
    role_id: UUID,
    request: UserRoleBindingCreate,
    _: ManagedTenant,
    service: Service,
) -> Response:
    await service.bind_user_role(organization_id, role_id, request.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{organization_id}/roles/{role_id}/departments",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def bind_department_role(
    organization_id: UUID,
    role_id: UUID,
    request: DepartmentRoleBindingCreate,
    _: ManagedTenant,
    service: Service,
) -> Response:
    await service.bind_department_role(organization_id, role_id, request.department_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{organization_id}/users/{user_id}/permissions", response_model=EffectivePermissionsResponse)
async def effective_permissions(
    organization_id: UUID,
    user_id: UUID,
    current_user: TenantUser,
    service: Service,
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> EffectivePermissionsResponse:
    if user_id != current_user.id:
        await ensure_permission(PermissionCode.SPACE_MANAGE, current_user, session)
    return EffectivePermissionsResponse(permissions=await service.permissions(organization_id, user_id))


@router.get("/{organization_id}/manage-check", status_code=status.HTTP_204_NO_CONTENT)
async def manage_check(
    _: TenantUser,
    __: Annotated[CurrentUser, Depends(require_permission(PermissionCode.SPACE_MANAGE))],
) -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


__all__ = ["router"]
