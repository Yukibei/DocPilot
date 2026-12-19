"""招标生成产物 HTTP 响应。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.tenders.domain.status import ArtifactQaStatus, TenderArtifactType


class TenderArtifactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    artifact_type: TenderArtifactType
    version_number: int
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    qa_status: ArtifactQaStatus
    created_at: datetime
    updated_at: datetime


__all__ = ["TenderArtifactResponse"]
