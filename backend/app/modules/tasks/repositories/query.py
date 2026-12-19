"""任务读取、可见性与分页查询仓储。"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.models import Document
from app.modules.identity.models import User
from app.modules.organizations.repository import OrganizationRepository
from app.modules.spaces.models import Space, SpaceMembership, SpaceRole
from app.modules.tasks.models import Task
from app.modules.tasks.states import TaskStatus


@dataclass(frozen=True, slots=True)
class TaskListRecord:
    task: Task
    actor_display_name: str | None


@dataclass(frozen=True, slots=True)
class TaskListPage:
    items: list[TaskListRecord]
    total: int


class TaskQueryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def tenant_task(self, organization_id: UUID, task_id: UUID) -> Task | None:
        return await self._session.scalar(select(Task).where(
            Task.id == task_id, Task.organization_id == organization_id
        ))

    async def can_access_task(self, task: Task, user_id: UUID) -> bool:
        if task.actor_user_id == user_id:
            return True
        codes = await OrganizationRepository(self._session).permission_codes_for_user(
            task.organization_id, user_id
        )
        if "space.manage" in codes:
            return True
        if task.space_id is None:
            return False
        manager = await self._session.scalar(select(SpaceMembership.id).where(
            SpaceMembership.space_id == task.space_id,
            SpaceMembership.user_id == user_id,
            SpaceMembership.role == SpaceRole.MANAGER,
        ))
        return manager is not None

    async def validate_submission(
        self, organization_id: UUID, user_id: UUID, space_id: UUID | None,
        document_id: UUID | None,
    ) -> tuple[bool, bool]:
        if space_id is None:
            return document_id is None, document_id is None
        visible = await self._session.scalar(
            select(SpaceMembership.id).join(Space).where(
                Space.id == space_id, Space.organization_id == organization_id,
                SpaceMembership.user_id == user_id,
            )
        )
        if visible is None:
            return False, False
        if document_id is None:
            return True, True
        document = await self._session.scalar(select(Document.id).where(
            Document.id == document_id, Document.space_id == space_id,
            Document.organization_id == organization_id, Document.status == "active",
        ))
        if document is None:
            return False, False
        codes = await OrganizationRepository(self._session).permission_codes_for_user(
            organization_id, user_id
        )
        return True, "document.view" in codes

    async def list_visible(
        self, organization_id: UUID, user_id: UUID, space_id: UUID | None,
        task_status: TaskStatus | None, page: int, page_size: int,
    ) -> TaskListPage:
        global_manager = "space.manage" in await OrganizationRepository(
            self._session
        ).permission_codes_for_user(organization_id, user_id)
        statement = select(Task, User.display_name).outerjoin(
            User, User.id == Task.actor_user_id
        ).where(Task.organization_id == organization_id)
        statement = self._apply_visibility(statement, user_id, global_manager)
        if space_id is not None:
            statement = statement.where(Task.space_id == space_id)
        if task_status is not None:
            statement = statement.where(Task.status == task_status)
        total = int(await self._session.scalar(
            select(func.count()).select_from(statement.subquery())
        ) or 0)
        rows = (await self._session.execute(
            statement.order_by(Task.created_at.desc(), Task.id.desc())
            .offset((page - 1) * page_size).limit(page_size)
        )).all()
        return TaskListPage(
            [TaskListRecord(task=row[0], actor_display_name=row[1]) for row in rows],
            total,
        )

    @staticmethod
    def _apply_visibility(
        statement: Select[tuple[Task, str | None]], user_id: UUID,
        global_manager: bool,
    ) -> Select[tuple[Task, str | None]]:
        if global_manager:
            return statement
        managed_spaces = select(SpaceMembership.space_id).where(
            SpaceMembership.user_id == user_id,
            SpaceMembership.role == SpaceRole.MANAGER,
        )
        return statement.where(or_(
            Task.actor_user_id == user_id, Task.space_id.in_(managed_spaces)
        ))


__all__ = ["TaskListPage", "TaskListRecord", "TaskQueryRepository"]
