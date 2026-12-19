"""文档 API 强类型契约。"""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field
from app.modules.tasks.payloads import StorageCleanupPayload


class DocumentUploadLimits(BaseModel):
    max_entries: int = Field(2048, ge=3, le=100_000)
    max_total_uncompressed: int = Field(200 * 1024 * 1024, ge=1024)
    max_entry_uncompressed: int = Field(50 * 1024 * 1024, ge=1024)
    max_compression_ratio: float = Field(100.0, gt=1, le=10_000)


class DocumentUploadResponse(BaseModel):
    document_id: UUID
    version_id: UUID
    version_number: int
    storage_key: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str


__all__ = ["DocumentUploadLimits", "DocumentUploadResponse", "StorageCleanupPayload"]
