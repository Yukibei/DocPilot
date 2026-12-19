"""空间授权、成员与偏好的持久化仓储。"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, case, func, literal, or_, select, union_all
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.models import User
from app.modules.organizations.models import Department, DepartmentMembership
from app.modules.spaces.models import (
    Space,
    SpaceKind,
    SpaceMembership,
    SpaceRole,
    UserPreference,
)


@dataclass(frozen=True, slots=True)
class AuthorizedSpace:
    id: UUID
    name: str
    kind: SpaceKind
    role: SpaceRole


class SpaceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _access(item: tuple[Space, str]) -> AuthorizedSpace:
        space, role = item
        return AuthorizedSpace(space.id, space.name, SpaceKind(space.kind), SpaceRole(role))

    @staticmethod
    def _access_statement(organization_id: UUID, user_id: UUID):
        role = case(
            (SpaceMembership.user_id.is_not(None), SpaceMembership.role),
            else_=literal(SpaceRole.VIEWER.value),
        ).label("effective_role")
        return (
            select(Space, role)
            .outerjoin(
                SpaceMembership,
                and_(
                    SpaceMembership.space_id == Space.id,
                    SpaceMembership.user_id == user_id,
                ),
            )
            .outerjoin(
                DepartmentMembership,
                and_(
                    Space.kind == SpaceKind.DEPARTMENT,
                    Space.department_id == DepartmentMembership.department_id,
                    DepartmentMembership.user_id == user_id,
                ),
            )
            .where(
                Space.organization_id == organization_id,
                or_(
                    SpaceMembership.user_id.is_not(None),
                    DepartmentMembership.user_id.is_not(None),
                ),
            )
        )

    async def authorized_spaces(
        self, organization_id: UUID, user_id: UUID
    ) -> list[AuthorizedSpace]:
        statement = self._access_statement(organization_id, user_id).order_by(
            Space.created_at, Space.id
        )
        return [self._access(item) for item in (await self._session.execute(statement)).all()]

    async def authorized_space(
        self, organization_id: UUID, user_id: UUID, space_id: UUID
    ) -> AuthorizedSpace | None:
        statement = self._access_statement(organization_id, user_id).where(
            Space.id == space_id
        )
        item = (await self._session.execute(statement)).one_or_none()
        return self._access(item) if item else None

    async def tenant_space(
        self, organization_id: UUID, space_id: UUID, *, lock: bool = False
    ) -> Space | None:
        statement = select(Space).where(
            Space.id == space_id, Space.organization_id == organization_id
        )
        if lock:
            statement = statement.with_for_update()
        return await self._session.scalar(statement)

    async def tenant_user(self, organization_id: UUID, user_id: UUID) -> User | None:
        return await self._session.scalar(
            select(User).where(User.id == user_id, User.organization_id == organization_id)
        )

    async def tenant_department(
        self, organization_id: UUID, department_id: UUID
    ) -> Department | None:
        return await self._session.scalar(
            select(Department).where(
                Department.id == department_id,
                Department.organization_id == organization_id,
            )
        )

    async def department_has_user(self, department_id: UUID, user_id: UUID) -> bool:
        statement = select(DepartmentMembership.id).where(
            DepartmentMembership.department_id == department_id,
            DepartmentMembership.user_id == user_id,
        )
        return await self._session.scalar(statement) is not None

    async def create_space(
        self,
        organization_id: UUID,
        creator_id: UUID,
        name: str,
        kind: SpaceKind,
        owner_user_id: UUID | None,
        department_id: UUID | None,
    ) -> AuthorizedSpace:
        space = Space(
            organization_id=organization_id,
            name=name,
            kind=kind,
            owner_user_id=owner_user_id,
            department_id=department_id,
        )
        self._session.add(space)
        await self._session.flush()
        manager_id = owner_user_id if kind is SpaceKind.PERSONAL else creator_id
        self._session.add(
            SpaceMembership(
                space_id=space.id, user_id=manager_id, role=SpaceRole.MANAGER
            )
        )
        await self._session.flush()
        return AuthorizedSpace(space.id, space.name, kind, SpaceRole.MANAGER)

    async def membership_role(self, space_id: UUID, user_id: UUID) -> SpaceRole | None:
        role = await self._session.scalar(
            select(SpaceMembership.role).where(
                SpaceMembership.space_id == space_id,
                SpaceMembership.user_id == user_id,
            )
        )
        return SpaceRole(role) if role else None

    async def is_manager(self, space_id: UUID, user_id: UUID) -> bool:
        return await self.membership_role(space_id, user_id) is SpaceRole.MANAGER

    async def manager_count(self, space_id: UUID) -> int:
        count = await self._session.scalar(
            select(func.count()).select_from(SpaceMembership).where(
                SpaceMembership.space_id == space_id,
                SpaceMembership.role == SpaceRole.MANAGER,
            )
        )
        return int(count or 0)

    async def upsert_member(
        self, space_id: UUID, user_id: UUID, role: SpaceRole
    ) -> None:
        statement = insert(SpaceMembership).values(
            space_id=space_id, user_id=user_id, access_level=role.value
        )
        await self._session.execute(
            statement.on_conflict_do_update(
                constraint="uq_space_memberships_pair",
                set_={"access_level": role.value},
            )
        )

    async def set_current_space_if_authorized(
        self, organization_id: UUID, user_id: UUID, space_id: UUID
    ) -> bool:
        direct = (
            select(Space.id.label("space_id"))
            .join(SpaceMembership, SpaceMembership.space_id == Space.id)
            .where(
                Space.id == space_id,
                Space.organization_id == organization_id,
                SpaceMembership.user_id == user_id,
            )
            .with_for_update(read=True, key_share=True, of=SpaceMembership)
            .cte("direct_access")
        )
        inherited = (
            select(Space.id.label("space_id"))
            .join(
                DepartmentMembership,
                DepartmentMembership.department_id == Space.department_id,
            )
            .where(
                Space.id == space_id,
                Space.organization_id == organization_id,
                Space.kind == SpaceKind.DEPARTMENT,
                DepartmentMembership.user_id == user_id,
            )
            .with_for_update(read=True, key_share=True, of=DepartmentMembership)
            .cte("department_access")
        )
        authorized = union_all(
            select(direct.c.space_id), select(inherited.c.space_id)
        ).limit(1).cte("authorized_space")
        source = select(literal(user_id), authorized.c.space_id)
        statement = insert(UserPreference).from_select(
            ["user_id", "current_space_id"], source
        )
        statement = statement.on_conflict_do_update(
            constraint="uq_user_preferences_user_id",
            set_={"current_space_id": statement.excluded.current_space_id},
        ).returning(UserPreference.current_space_id)
        return (await self._session.scalar(statement)) is not None


__all__ = ["AuthorizedSpace", "SpaceRepository"]
