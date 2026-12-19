"""招标活动事件与项目消息仓储。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.tenders.activity.models import (
    TenderEventType,
    TenderMessageRole,
    TenderMessageStatus,
    TenderProjectMessage,
    TenderTaskEvent,
)


class TenderActivityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append_event(
        self,
        *,
        project_id: UUID,
        task_id: UUID | None,
        event_type: TenderEventType,
        stage: str,
        progress: int,
        title: str,
        detail: str | None = None,
        page_number: int | None = None,
        item_count: int | None = None,
    ) -> TenderTaskEvent:
        event = TenderTaskEvent(
            project_id=project_id,
            task_id=task_id,
            event_type=event_type,
            stage=stage,
            progress=progress,
            title=title,
            detail=detail,
            page_number=page_number,
            item_count=item_count,
        )
        self._session.add(event)
        await self._session.flush()
        return event

    async def events_after(
        self, project_id: UUID, after_sequence: int, limit: int
    ) -> tuple[TenderTaskEvent, ...]:
        items = await self._session.scalars(
            select(TenderTaskEvent)
            .where(
                TenderTaskEvent.project_id == project_id,
                TenderTaskEvent.sequence > after_sequence,
            )
            .order_by(TenderTaskEvent.sequence)
            .limit(limit)
        )
        return tuple(items)

    async def add_message(
        self,
        *,
        project_id: UUID,
        role: TenderMessageRole,
        content: str,
        status: TenderMessageStatus = TenderMessageStatus.COMPLETED,
        user_id: UUID | None = None,
        task_id: UUID | None = None,
    ) -> TenderProjectMessage:
        message = TenderProjectMessage(
            project_id=project_id,
            task_id=task_id,
            created_by_user_id=user_id,
            role=role,
            status=status,
            content=content,
        )
        self._session.add(message)
        await self._session.flush()
        return message

    async def messages(
        self, project_id: UUID, limit: int
    ) -> tuple[TenderProjectMessage, ...]:
        recent = (
            select(TenderProjectMessage)
            .where(TenderProjectMessage.project_id == project_id)
            .order_by(TenderProjectMessage.created_at.desc(), TenderProjectMessage.id.desc())
            .limit(limit)
            .subquery()
        )
        items = await self._session.scalars(
            select(TenderProjectMessage)
            .join(recent, recent.c.id == TenderProjectMessage.id)
            .order_by(TenderProjectMessage.created_at, TenderProjectMessage.id)
        )
        return tuple(items)


__all__ = ["TenderActivityRepository"]
