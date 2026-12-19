"""企业空间、成员身份与用户偏好 ORM 模型。"""
from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import (
    Base,
    CreatedAtMixin,
    UpdatedAtMixin,
    UUIDPrimaryKeyMixin,
)


class SpaceKind(StrEnum):
    PERSONAL = "personal"
    DEPARTMENT = "department"
    PROJECT = "project"


class SpaceRole(StrEnum):
    VIEWER = "viewer"
    EDITOR = "editor"
    MANAGER = "manager"


class Space(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "spaces"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_spaces_organization_name"),
        CheckConstraint(
            "(kind='personal' AND owner_user_id IS NOT NULL AND department_id IS NULL) OR "
            "(kind='department' AND department_id IS NOT NULL AND owner_user_id IS NULL) OR "
            "(kind='project' AND owner_user_id IS NULL AND department_id IS NULL)",
            name="ck_spaces_kind_binding",
        ),
        Index(
            "uq_spaces_personal_owner",
            "owner_user_id",
            unique=True,
            postgresql_where=text("kind='personal'"),
        ),
        Index(
            "uq_spaces_department_binding",
            "department_id",
            unique=True,
            postgresql_where=text("kind='department'"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
    )
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[SpaceKind] = mapped_column(
        String(20), default=SpaceKind.PROJECT, server_default=text("'project'")
    )
    owner_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    department_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=True,
    )


class SpaceMembership(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "space_memberships"
    __table_args__ = (
        UniqueConstraint("space_id", "user_id", name="uq_space_memberships_pair"),
        CheckConstraint(
            "access_level IN ('viewer','editor','manager')",
            name="ck_space_memberships_access",
        ),
    )

    space_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    role: Mapped[SpaceRole] = mapped_column(
        "access_level", String(20), default=SpaceRole.VIEWER
    )


class UserPreference(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_preferences_user_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    current_space_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("spaces.id", ondelete="SET NULL"),
        nullable=True,
    )


__all__ = ["Space", "SpaceKind", "SpaceMembership", "SpaceRole", "UserPreference"]
