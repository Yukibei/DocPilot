"""CAD 正式资产 API 契约。"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.knowledge.cad.assets.repository import CadAssetResult


class CadDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    space_id: UUID
    original_filename: str
    content_type: str
    source_size_bytes: int
    source_sha256: str
    source_version_number: int
    current_analysis_version: int
    status: str
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class CadAnalysisRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    document_id: UUID
    version_number: int
    status: str
    schema_version: str | None
    parser_version: str | None
    drawing_count: int
    title_field_count: int
    axis_count: int
    axis_group_count: int
    member_candidate_count: int
    member_count: int
    dimension_count: int
    weld_count: int
    material_count: int
    review_required_count: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class CadArtifactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    analysis_run_id: UUID
    artifact_type: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class CadAssetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: CadDocumentResponse
    run: CadAnalysisRunResponse
    artifacts: tuple[CadArtifactResponse, ...]

    @classmethod
    def from_result(cls, result: CadAssetResult) -> "CadAssetResponse":
        return cls(
            document=CadDocumentResponse.model_validate(result.document),
            run=CadAnalysisRunResponse.model_validate(result.run),
            artifacts=tuple(
                CadArtifactResponse.model_validate(item) for item in result.artifacts
            ),
        )


__all__ = [
    "CadAnalysisRunResponse",
    "CadArtifactResponse",
    "CadAssetResponse",
    "CadDocumentResponse",
]
