"""企业工作台空间范围汇总服务。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.dashboard.schemas import (
    DashboardSummary, EditingTask, FavoriteSpace, PendingApproval, RecentDocument,
)
from app.modules.approvals.models import ApprovalStatus
from app.modules.approvals.repository import ApprovalRepository
from app.modules.documents.models import Document, DocumentVersion
from app.modules.spaces.access import SpaceAccessSnapshot, lock_space_access
from app.modules.spaces.permissions import PermissionCode
from app.modules.spaces.repository import SpaceRepository
from app.modules.tasks.models import Task
from app.modules.tasks.states import TaskStatus


class DashboardService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._spaces = SpaceRepository(session)

    async def summary(
        self, organization_id: UUID, user_id: UUID, space_id: UUID
    ) -> DashboardSummary:
        access = await lock_space_access(
            self._session, organization_id, user_id, space_id
        )
        if access is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "空间不存在")
        documents = (
            await self._recent_documents(space_id)
            if PermissionCode.DOCUMENT_VIEW in access.permissions else []
        )
        tasks = await self._editing_tasks(
            organization_id, user_id, space_id, access
        )
        approvals = await self._pending_approvals(
            organization_id, space_id
        ) if access.can_manage else []
        favorites = [
            FavoriteSpace(space_id=item.id, name=item.name, kind=item.kind, role=item.role)
            for item in await self._spaces.authorized_spaces(organization_id, user_id)
        ]
        return DashboardSummary(
            recent_documents=documents,
            pending_approvals=approvals,
            editing_tasks=tasks,
            favorite_spaces=favorites,
            notifications=[],
        )

    async def _recent_documents(self, space_id: UUID) -> list[RecentDocument]:
        ranked = select(
            DocumentVersion.id.label("version_id"),
            func.row_number().over(
                partition_by=DocumentVersion.document_id,
                order_by=DocumentVersion.version_number.desc(),
            ).label("rank"),
        ).subquery()
        rows = await self._session.execute(
            select(Document, DocumentVersion)
            .join(DocumentVersion, DocumentVersion.document_id == Document.id)
            .join(ranked, ranked.c.version_id == DocumentVersion.id)
            .where(Document.space_id == space_id, Document.status == "active")
            .where(ranked.c.rank == 1)
            .order_by(DocumentVersion.created_at.desc())
            .limit(10)
        )
        return [
            RecentDocument(
                document_id=document.id, space_id=document.space_id,
                title=document.title, version_number=version.version_number,
                modified_by_user_id=version.created_by_user_id,
                modified_at=version.created_at,
            )
            for document, version in rows.all()
        ]

    async def _pending_approvals(
        self, organization_id: UUID, space_id: UUID
    ) -> list[PendingApproval]:
        page = await ApprovalRepository(self._session).list(
            organization_id, space_id, ApprovalStatus.PENDING, 1, 10
        )
        return [
            PendingApproval(
                approval_id=record.approval.id,
                document_id=record.approval.document_id,
                document_title=record.document_title,
                version_number=record.version_number,
                submitted_by_user_id=record.approval.submitted_by_user_id,
                submitted_by_display_name=record.submitter_name,
                submitted_at=record.approval.submitted_at,
            )
            for record in page.items
        ]

    async def _editing_tasks(
        self, organization_id: UUID, user_id: UUID, space_id: UUID,
        access: SpaceAccessSnapshot,
    ) -> list[EditingTask]:
        rows = await self._session.scalars(
            select(Task).where(
                Task.organization_id == organization_id,
                Task.space_id == space_id,
                Task.status.in_((TaskStatus.QUEUED, TaskStatus.CLAIMED, TaskStatus.RUNNING)),
                *(() if access.can_manage else (Task.actor_user_id == user_id,)),
            ).order_by(Task.created_at.desc()).limit(20)
        )
        return [
            EditingTask(
                task_id=item.id, space_id=space_id, task_type=item.task_type,
                status=item.status, stage=item.stage, progress=item.progress,
            )
            for item in rows
        ]


__all__ = ["DashboardService"]
