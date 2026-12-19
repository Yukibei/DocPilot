"""组织、部门与 RBAC 业务服务。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.modules.organizations.models import Department, Organization, Role
from app.modules.organizations.repository import OrganizationRepository
from app.modules.organizations.schemas import DepartmentTreeNode, RoleCreate
from app.modules.spaces.permissions import PermissionCode


class OrganizationService:
    def __init__(self, repository: OrganizationRepository) -> None:
        self._repository = repository

    async def get_organization(self, tenant_id: UUID, resource_id: UUID) -> Organization:
        if tenant_id != resource_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "组织不存在")
        organization = await self._repository.organization(resource_id)
        if organization is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "组织不存在")
        return organization

    async def create_department(self, organization_id: UUID, name: str, parent_id: UUID | None) -> Department:
        await self.get_organization(organization_id, organization_id)
        if parent_id is not None and await self._repository.department(organization_id, parent_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "上级部门不存在")
        return await self._repository.add_department(organization_id, name, parent_id)

    async def department_tree(self, organization_id: UUID) -> list[DepartmentTreeNode]:
        departments = await self._repository.departments(organization_id)
        nodes = {item.id: DepartmentTreeNode(id=item.id, name=item.name, parent_id=item.parent_id) for item in departments}
        roots: list[DepartmentTreeNode] = []
        for department in departments:
            node = nodes[department.id]
            if department.parent_id is None:
                roots.append(node)
            elif department.parent_id in nodes:
                nodes[department.parent_id].children.append(node)
        return roots

    async def add_member(self, organization_id: UUID, department_id: UUID, user_id: UUID) -> None:
        if await self._repository.department(organization_id, department_id) is None or await self._repository.user(organization_id, user_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "部门或用户不存在")
        await self._repository.add_membership(department_id, user_id)

    async def create_role(self, organization_id: UUID, request: RoleCreate) -> Role:
        return await self._repository.add_role(organization_id, request.name, request.code, [code.value for code in request.permission_codes])

    async def bind_user_role(self, organization_id: UUID, role_id: UUID, user_id: UUID) -> None:
        if await self._repository.role(organization_id, role_id) is None or await self._repository.user(organization_id, user_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "角色或用户不存在")
        await self._repository.add_user_role(role_id, user_id)

    async def bind_department_role(self, organization_id: UUID, role_id: UUID, department_id: UUID) -> None:
        if await self._repository.role(organization_id, role_id) is None or await self._repository.department(organization_id, department_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "角色或部门不存在")
        await self._repository.add_department_role(role_id, department_id)

    async def permissions(self, organization_id: UUID, user_id: UUID) -> list[PermissionCode]:
        if await self._repository.user(organization_id, user_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "用户不存在")
        codes = await self._repository.permission_codes_for_user(organization_id, user_id)
        return sorted((PermissionCode(code) for code in codes), key=lambda item: item.value)


__all__ = ["OrganizationService"]
