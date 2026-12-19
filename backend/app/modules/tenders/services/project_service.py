"""招标项目查询服务。"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.modules.tenders.persistence.project_models import TenderProject
from app.modules.tenders.persistence.project_repository import TenderProjectRepository


class TenderProjectService:
    def __init__(self, repository: TenderProjectRepository) -> None:
        self._repository = repository

    async def get(
        self, organization_id: UUID, space_id: UUID, project_id: UUID
    ) -> TenderProject:
        project = await self._repository.visible_project(
            organization_id, space_id, project_id
        )
        if project is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "招标处理项目不存在")
        return project


__all__ = ["TenderProjectService"]
