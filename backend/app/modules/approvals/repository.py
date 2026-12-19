"""审批请求写入、条件决策与队列查询仓储。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.approvals.models import ApprovalRequest, ApprovalStatus
from app.modules.documents.models import Document, DocumentVersion
from app.modules.identity.models import User
from app.modules.spaces.models import SpaceMembership


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    approval: ApprovalRequest
    document_title: str
    version_number: int
    submitter_name: str


@dataclass(frozen=True, slots=True)
class ApprovalPage:
    items: list[ApprovalRecord]
    total: int


class ApprovalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def visible_version(
        self, organization_id: UUID, user_id: UUID, space_id: UUID,
        document_id: UUID, version_id: UUID,
    ) -> bool:
        found = await self._session.scalar(
            select(DocumentVersion.id).join(Document).join(
                SpaceMembership, SpaceMembership.space_id == Document.space_id
            ).where(
                DocumentVersion.id == version_id, DocumentVersion.document_id == document_id,
                Document.id == document_id, Document.space_id == space_id,
                Document.organization_id == organization_id,
                SpaceMembership.user_id == user_id,
            )
        )
        return found is not None

    async def create(
        self, organization_id: UUID, user_id: UUID, space_id: UUID,
        document_id: UUID, version_id: UUID,
    ) -> ApprovalRequest | None:
        now = datetime.now(UTC)
        statement = insert(ApprovalRequest).values(
            organization_id=organization_id, space_id=space_id,
            document_id=document_id, document_version_id=version_id,
            submitted_by_user_id=user_id, status=ApprovalStatus.PENDING.value,
            submitted_at=now,
        ).on_conflict_do_nothing(
            index_elements=[ApprovalRequest.document_version_id],
            index_where=ApprovalRequest.status == ApprovalStatus.PENDING,
        ).returning(ApprovalRequest.id)
        approval_id = (await self._session.execute(statement)).scalar_one_or_none()
        if approval_id is None:
            return None
        return await self._session.scalar(select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id
        ))

    async def get_record(
        self, organization_id: UUID, approval_id: UUID
    ) -> ApprovalRecord | None:
        row = (await self._session.execute(self._base_query().where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.organization_id == organization_id,
        ))).one_or_none()
        return self._record(row) if row is not None else None

    async def list(
        self, organization_id: UUID, space_id: UUID | None,
        approval_status: ApprovalStatus | None, page: int, page_size: int,
    ) -> ApprovalPage:
        statement = self._base_query().where(
            ApprovalRequest.organization_id == organization_id
        )
        if space_id is not None:
            statement = statement.where(ApprovalRequest.space_id == space_id)
        if approval_status is not None:
            statement = statement.where(ApprovalRequest.status == approval_status)
        total = int(await self._session.scalar(
            select(func.count()).select_from(statement.subquery())
        ) or 0)
        rows = (await self._session.execute(
            statement.order_by(ApprovalRequest.submitted_at.desc())
            .offset((page - 1) * page_size).limit(page_size)
        )).all()
        return ApprovalPage([self._record(row) for row in rows], total)

    async def decide(
        self, organization_id: UUID, approval_id: UUID, reviewer_id: UUID,
        decision: ApprovalStatus, comment: str,
    ) -> bool:
        now = datetime.now(UTC)
        result = await self._session.execute(update(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.organization_id == organization_id,
            ApprovalRequest.status == ApprovalStatus.PENDING,
        ).values(
            status=decision, reviewed_by_user_id=reviewer_id,
            comment=comment, decided_at=now,
        ).returning(ApprovalRequest.id))
        return result.scalar_one_or_none() is not None

    @staticmethod
    def _base_query():
        return select(
            ApprovalRequest, Document.title, DocumentVersion.version_number,
            User.display_name,
        ).join(Document, Document.id == ApprovalRequest.document_id).join(
            DocumentVersion, DocumentVersion.id == ApprovalRequest.document_version_id
        ).join(User, User.id == ApprovalRequest.submitted_by_user_id)

    @staticmethod
    def _record(row: object) -> ApprovalRecord:
        approval, title, version_number, submitter = row
        return ApprovalRecord(approval, str(title), int(version_number), str(submitter))


__all__ = ["ApprovalPage", "ApprovalRecord", "ApprovalRepository"]
