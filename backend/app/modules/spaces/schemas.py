"""空间 API 的强类型请求与响应契约。"""
from __future__ import annotations

from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.spaces.models import SpaceKind, SpaceRole


class SpaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    kind: SpaceKind
    owner_user_id: UUID | None = None
    department_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("空间名称不得为空")
        return stripped

    @model_validator(mode="after")
    def validate_binding(self) -> Self:
        valid = (
            self.kind is SpaceKind.PERSONAL
            and self.owner_user_id is not None
            and self.department_id is None
        ) or (
            self.kind is SpaceKind.DEPARTMENT
            and self.department_id is not None
            and self.owner_user_id is None
        ) or (
            self.kind is SpaceKind.PROJECT
            and self.owner_user_id is None
            and self.department_id is None
        )
        if not valid:
            raise ValueError("空间类型与归属字段不匹配")
        return self


class SpaceMemberUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    role: SpaceRole


class SpaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    kind: SpaceKind
    role: SpaceRole


class CurrentSpaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: UUID


class CurrentSpaceResponse(BaseModel):
    current_space_id: UUID


__all__ = [
    "CurrentSpaceResponse",
    "CurrentSpaceUpdate",
    "SpaceCreate",
    "SpaceMemberUpsert",
    "SpaceResponse",
]
