"""持久任务判别联合载荷。"""
from __future__ import annotations

from typing import Annotated, Literal, TypedDict, cast
from uuid import UUID

from pydantic import BaseModel, Field, TypeAdapter


class HealthProbePayload(BaseModel):
    kind: Literal["health_probe"] = "health_probe"


class DocumentMetadataProbePayload(BaseModel):
    kind: Literal["document_metadata_probe"] = "document_metadata_probe"
    document_id: UUID


class StorageCleanupPayload(BaseModel):
    kind: Literal["storage.cleanup"] = "storage.cleanup"
    organization_id: UUID
    actor_user_id: UUID
    object_key: str = Field(min_length=1, max_length=1024)
    reason: str = Field(min_length=1, max_length=100)


class TenderAnalyzePayload(BaseModel):
    kind: Literal["tender.analyze"] = "tender.analyze"
    project_id: UUID


class TenderGeneratePayload(BaseModel):
    kind: Literal["tender.generate"] = "tender.generate"
    project_id: UUID
    analysis_revision: int = Field(ge=1)


class HealthProbeResult(BaseModel):
    kind: Literal["health_probe"] = "health_probe"
    ok: bool = True
    detail: str = Field(max_length=500)


class DocumentMetadataResult(BaseModel):
    kind: Literal["document_metadata_probe"] = "document_metadata_probe"
    ok: bool = True
    document_id: UUID
    detail: str = Field(max_length=500)


class StorageCleanupResult(BaseModel):
    kind: Literal["storage.cleanup"] = "storage.cleanup"
    ok: bool = True
    object_key: str
    detail: str = Field(max_length=500)


class TenderAnalyzeResult(BaseModel):
    kind: Literal["tender.analyze"] = "tender.analyze"
    ok: bool = True
    project_id: UUID
    page_count: int = Field(ge=1)
    chapter_count: int = Field(ge=0)
    clause_count: int = Field(ge=0)
    ocr_required_pages: tuple[int, ...] = ()


class TenderGenerateResult(BaseModel):
    kind: Literal["tender.generate"] = "tender.generate"
    ok: bool = True
    project_id: UUID
    version_number: int = Field(ge=1)
    artifact_ids: tuple[UUID, ...]


TaskPayload = Annotated[
    HealthProbePayload | DocumentMetadataProbePayload | StorageCleanupPayload
    | TenderAnalyzePayload | TenderGeneratePayload,
    Field(discriminator="kind"),
]
PublicTaskPayload = Annotated[
    HealthProbePayload | DocumentMetadataProbePayload,
    Field(discriminator="kind"),
]
TaskResult = Annotated[
    HealthProbeResult | DocumentMetadataResult | StorageCleanupResult
    | TenderAnalyzeResult | TenderGenerateResult,
    Field(discriminator="kind"),
]
TASK_PAYLOAD_ADAPTER = TypeAdapter(TaskPayload)


class HealthProbeRecord(TypedDict):
    kind: Literal["health_probe"]


class DocumentMetadataProbeRecord(TypedDict):
    kind: Literal["document_metadata_probe"]
    document_id: str


class StorageCleanupRecord(TypedDict):
    kind: Literal["storage.cleanup"]
    organization_id: str
    actor_user_id: str
    object_key: str
    reason: str


class TenderAnalyzeRecord(TypedDict):
    kind: Literal["tender.analyze"]
    project_id: str


class TenderGenerateRecord(TypedDict):
    kind: Literal["tender.generate"]
    project_id: str
    analysis_revision: int


class HealthProbeResultRecord(TypedDict):
    kind: Literal["health_probe"]
    ok: bool
    detail: str


class DocumentMetadataResultRecord(TypedDict):
    kind: Literal["document_metadata_probe"]
    ok: bool
    document_id: str
    detail: str


class StorageCleanupResultRecord(TypedDict):
    kind: Literal["storage.cleanup"]
    ok: bool
    object_key: str
    detail: str


class TenderAnalyzeResultRecord(TypedDict):
    kind: Literal["tender.analyze"]
    ok: bool
    project_id: str
    page_count: int
    chapter_count: int
    clause_count: int
    ocr_required_pages: list[int]


class TenderGenerateResultRecord(TypedDict):
    kind: Literal["tender.generate"]
    ok: bool
    project_id: str
    version_number: int
    artifact_ids: list[str]


TaskPayloadRecord = (
    HealthProbeRecord | DocumentMetadataProbeRecord | StorageCleanupRecord
    | TenderAnalyzeRecord | TenderGenerateRecord
)
TaskResultRecord = (
    HealthProbeResultRecord | DocumentMetadataResultRecord | StorageCleanupResultRecord
    | TenderAnalyzeResultRecord | TenderGenerateResultRecord
)


def serialize_payload(payload: TaskPayload) -> TaskPayloadRecord:
    return cast(TaskPayloadRecord, payload.model_dump(mode="json"))


def serialize_result(result: TaskResult) -> TaskResultRecord:
    return cast(TaskResultRecord, result.model_dump(mode="json"))

__all__ = ["DocumentMetadataProbePayload", "DocumentMetadataResult", "HealthProbePayload", "HealthProbeResult", "PublicTaskPayload", "StorageCleanupPayload", "StorageCleanupResult", "TenderAnalyzePayload", "TenderAnalyzeResult", "TenderGeneratePayload", "TenderGenerateResult", "TASK_PAYLOAD_ADAPTER", "TaskPayload", "TaskPayloadRecord", "TaskResult", "TaskResultRecord", "serialize_payload", "serialize_result"]
