"""演示预览的强类型领域模型。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from uuid import UUID


class PreviewTaskStatus(StrEnum):
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"


class PreviewDocumentKind(StrEnum):
    MANDATORY_CLAUSES = "mandatory_clauses"
    EVALUATION_CHAPTER = "evaluation_chapter"
    BID_DRAFT = "bid_draft"


@dataclass(frozen=True, slots=True)
class PreviewDocumentSpec:
    kind: PreviewDocumentKind
    filename: str
    path: Path


@dataclass(frozen=True, slots=True)
class PreviewTask:
    id: UUID
    organization_id: UUID
    space_id: UUID
    user_id: UUID
    title: str
    source_filename: str
    source_size_bytes: int
    source_sha256: str
    created_at: datetime
    release_offsets_seconds: tuple[int, ...] = ()


__all__ = [
    "PreviewDocumentKind",
    "PreviewDocumentSpec",
    "PreviewTask",
    "PreviewTaskStatus",
]
