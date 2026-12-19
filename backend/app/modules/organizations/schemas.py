"""组织与 RBAC 的强类型 API 契约。"""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.spaces.permissions import PermissionCode


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    slug: str


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    parent_id: UUID | None = None


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    parent_id: UUID | None


class DepartmentTreeNode(DepartmentResponse):
    children: list["DepartmentTreeNode"] = Field(default_factory=list)


class MemberBindingCreate(BaseModel):
    user_id: UUID


class DepartmentRoleBindingCreate(BaseModel):
    department_id: UUID


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    code: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    permission_codes: list[PermissionCode] = Field(min_length=1, max_length=8)

    @field_validator("permission_codes")
    @classmethod
    def reject_duplicate_permissions(
        cls, value: list[PermissionCode]
    ) -> list[PermissionCode]:
        if len(set(value)) != len(value):
            raise ValueError("权限码不得重复")
        return value


class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    code: str
    permission_codes: list[PermissionCode]


class UserRoleBindingCreate(BaseModel):
    user_id: UUID


class BindingResponse(BaseModel):
    id: UUID


class EffectivePermissionsResponse(BaseModel):
    permissions: list[PermissionCode]


__all__ = ["BindingResponse", "DepartmentCreate", "DepartmentResponse", "DepartmentRoleBindingCreate", "DepartmentTreeNode", "EffectivePermissionsResponse", "MemberBindingCreate", "OrganizationResponse", "RoleCreate", "RoleResponse", "UserRoleBindingCreate"]
