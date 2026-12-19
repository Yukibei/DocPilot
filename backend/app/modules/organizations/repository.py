"""组织与 RBAC 持久化仓储。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.models import User
from app.modules.organizations.models import (
    Department, DepartmentMembership, DepartmentRoleBinding, Organization,
    Permission, Role, RolePermission, UserRoleBinding,
)


class OrganizationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def organization(self, organization_id: UUID) -> Organization | None:
        return await self._session.scalar(select(Organization).where(Organization.id == organization_id))

    async def department(self, organization_id: UUID, department_id: UUID) -> Department | None:
        return await self._session.scalar(select(Department).where(Department.id == department_id, Department.organization_id == organization_id))

    async def departments(self, organization_id: UUID) -> list[Department]:
        result = await self._session.scalars(select(Department).where(Department.organization_id == organization_id).order_by(Department.created_at, Department.id))
        return list(result)

    async def user(self, organization_id: UUID, user_id: UUID) -> User | None:
        return await self._session.scalar(select(User).where(User.id == user_id, User.organization_id == organization_id))

    async def role(self, organization_id: UUID, role_id: UUID) -> Role | None:
        return await self._session.scalar(select(Role).where(Role.id == role_id, Role.organization_id == organization_id))

    async def add_department(self, organization_id: UUID, name: str, parent_id: UUID | None) -> Department:
        department = Department(organization_id=organization_id, name=name, parent_id=parent_id)
        self._session.add(department)
        await self._session.flush()
        return department

    async def add_membership(self, department_id: UUID, user_id: UUID) -> None:
        await self._session.execute(
            insert(DepartmentMembership)
            .values(department_id=department_id, user_id=user_id)
            .on_conflict_do_nothing(constraint="uq_department_memberships_pair")
        )

    async def add_role(self, organization_id: UUID, name: str, code: str, permission_codes: list[str]) -> Role:
        role = Role(organization_id=organization_id, name=name, code=code)
        self._session.add(role)
        await self._session.flush()
        await self._session.execute(
            insert(Permission)
            .values([{"code": code, "description": ""} for code in permission_codes])
            .on_conflict_do_nothing(index_elements=[Permission.code])
        )
        permissions = list(
            await self._session.scalars(
                select(Permission).where(Permission.code.in_(permission_codes))
            )
        )
        await self._session.execute(
            insert(RolePermission).values(
                [{"role_id": role.id, "permission_id": item.id} for item in permissions]
            )
        )
        return role

    async def add_user_role(self, role_id: UUID, user_id: UUID) -> None:
        await self._session.execute(
            insert(UserRoleBinding)
            .values(role_id=role_id, user_id=user_id)
            .on_conflict_do_nothing(constraint="uq_user_role_bindings_pair")
        )

    async def add_department_role(self, role_id: UUID, department_id: UUID) -> None:
        await self._session.execute(
            insert(DepartmentRoleBinding)
            .values(role_id=role_id, department_id=department_id)
            .on_conflict_do_nothing(constraint="uq_department_role_bindings_pair")
        )

    async def permission_codes_for_user(self, organization_id: UUID, user_id: UUID) -> set[str]:
        direct = (
            select(Permission.code).join(RolePermission).join(Role)
            .join(UserRoleBinding, UserRoleBinding.role_id == Role.id)
            .where(UserRoleBinding.user_id == user_id, Role.organization_id == organization_id)
        )
        inherited = (
            select(Permission.code).join(RolePermission).join(Role)
            .join(DepartmentRoleBinding, DepartmentRoleBinding.role_id == Role.id)
            .join(DepartmentMembership, DepartmentMembership.department_id == DepartmentRoleBinding.department_id)
            .join(Department, Department.id == DepartmentRoleBinding.department_id)
            .where(DepartmentMembership.user_id == user_id, Department.organization_id == organization_id, Role.organization_id == organization_id)
        )
        direct_codes = set((await self._session.scalars(direct)).all())
        inherited_codes = set((await self._session.scalars(inherited)).all())
        return direct_codes | inherited_codes


__all__ = ["OrganizationRepository"]
