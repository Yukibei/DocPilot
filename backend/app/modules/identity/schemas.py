"""身份 API 的强类型契约。"""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=4096)


class CurrentUser(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: UUID
    organization_id: UUID
    email: str
    display_name: str


class CurrentUserResponse(CurrentUser):
    pass


class AuthMethodResponse(BaseModel):
    method: Literal["password", "ldap", "oidc"]
    label: str


__all__ = [
    "AuthMethodResponse",
    "CurrentUser",
    "CurrentUserResponse",
    "LoginRequest",
]
