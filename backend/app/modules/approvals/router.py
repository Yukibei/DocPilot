"""审批提交、队列、详情与决策 HTTP 路由。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.approvals.models import ApprovalStatus
from app.modules.approvals.repository import ApprovalRepository
from app.modules.approvals.schemas import ApprovalCreate, ApprovalDecision, ApprovalListResponse, ApprovalResponse
from app.modules.approvals.service import ApprovalService
from app.modules.identity.dependencies import get_current_user, get_identity_session
from app.modules.identity.schemas import CurrentUser

router = APIRouter(prefix="/approvals", tags=["approvals"])


def get_service(
    session: Annotated[AsyncSession, Depends(get_identity_session)],
) -> ApprovalService:
    return ApprovalService(ApprovalRepository(session), session)


@router.post("", response_model=ApprovalResponse, status_code=status.HTTP_201_CREATED)
async def submit_approval(
    request: ApprovalCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ApprovalService, Depends(get_service)],
) -> ApprovalResponse:
    return await service.submit(user, request)


@router.get("", response_model=ApprovalListResponse)
async def list_approvals(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ApprovalService, Depends(get_service)],
    space_id: UUID | None = None,
    approval_status: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApprovalListResponse:
    return await service.list(user, space_id, approval_status, page, page_size)


@router.get("/{approval_id}", response_model=ApprovalResponse)
async def get_approval(
    approval_id: UUID, user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ApprovalService, Depends(get_service)],
) -> ApprovalResponse:
    return await service.get(user, approval_id)


async def _decide(
    approval_id: UUID, decision: ApprovalStatus, request: ApprovalDecision,
    user: CurrentUser, service: ApprovalService,
) -> ApprovalResponse:
    return await service.decide(user, approval_id, decision, request.comment)


@router.post("/{approval_id}/approve", response_model=ApprovalResponse)
async def approve(
    approval_id: UUID, request: ApprovalDecision,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ApprovalService, Depends(get_service)],
) -> ApprovalResponse:
    return await _decide(approval_id, ApprovalStatus.APPROVED, request, user, service)


@router.post("/{approval_id}/reject", response_model=ApprovalResponse)
async def reject(
    approval_id: UUID, request: ApprovalDecision,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[ApprovalService, Depends(get_service)],
) -> ApprovalResponse:
    return await _decide(approval_id, ApprovalStatus.REJECTED, request, user, service)


__all__ = ["router"]
