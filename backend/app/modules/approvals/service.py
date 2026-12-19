"""审批权限、资源可见性与状态转换服务。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.approvals.models import ApprovalStatus
from app.modules.approvals.repository import ApprovalRecord, ApprovalRepository
from app.modules.approvals.schemas import ApprovalCreate, ApprovalListResponse, ApprovalResponse
from app.modules.identity.schemas import CurrentUser
from app.modules.spaces.permissions import PermissionCode, ensure_permission


class ApprovalService:
    def __init__(self, repository: ApprovalRepository, session: AsyncSession) -> None:
        self._repository = repository
        self._session = session

    async def submit(self, user: CurrentUser, request: ApprovalCreate) -> ApprovalResponse:
        await ensure_permission(PermissionCode.APPROVAL_SUBMIT, user, self._session)
        if not await self._repository.visible_version(
            user.organization_id, user.id, request.space_id,
            request.document_id, request.document_version_id,
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "文档版本不存在")
        approval = await self._repository.create(
            user.organization_id, user.id, request.space_id,
            request.document_id, request.document_version_id,
        )
        if approval is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "该版本已有待处理审批")
        await self._session.commit()
        record = await self._repository.get_record(user.organization_id, approval.id)
        assert record is not None
        return self._response(record)

    async def list(
        self, user: CurrentUser, space_id: UUID | None,
        approval_status: ApprovalStatus | None, page: int, page_size: int,
    ) -> ApprovalListResponse:
        await ensure_permission(PermissionCode.APPROVAL_REVIEW, user, self._session)
        result = await self._repository.list(
            user.organization_id, space_id, approval_status, page, page_size
        )
        return ApprovalListResponse(
            items=[self._response(item) for item in result.items],
            total=result.total, page=page, page_size=page_size,
        )

    async def get(self, user: CurrentUser, approval_id: UUID) -> ApprovalResponse:
        await ensure_permission(PermissionCode.APPROVAL_REVIEW, user, self._session)
        record = await self._repository.get_record(user.organization_id, approval_id)
        if record is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "审批不存在")
        return self._response(record)

    async def decide(
        self, user: CurrentUser, approval_id: UUID,
        decision: ApprovalStatus, comment: str,
    ) -> ApprovalResponse:
        await ensure_permission(PermissionCode.APPROVAL_REVIEW, user, self._session)
        existing = await self._repository.get_record(user.organization_id, approval_id)
        if existing is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "审批不存在")
        if not await self._repository.decide(
            user.organization_id, approval_id, user.id, decision, comment
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "审批已被处理")
        await self._session.commit()
        updated = await self._repository.get_record(user.organization_id, approval_id)
        assert updated is not None
        return self._response(updated)

    @staticmethod
    def _response(record: ApprovalRecord) -> ApprovalResponse:
        item = record.approval
        return ApprovalResponse(
            id=item.id, organization_id=item.organization_id, space_id=item.space_id,
            document_id=item.document_id, document_version_id=item.document_version_id,
            document_title=record.document_title, version_number=record.version_number,
            submitted_by_user_id=item.submitted_by_user_id,
            submitted_by_display_name=record.submitter_name,
            reviewed_by_user_id=item.reviewed_by_user_id, status=item.status,
            comment=item.comment, submitted_at=item.submitted_at, decided_at=item.decided_at,
        )


__all__ = ["ApprovalService"]
