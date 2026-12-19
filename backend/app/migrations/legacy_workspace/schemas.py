"""旧工作区迁移的强类型契约。"""
from __future__ import annotations

from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LegacyVersion(BaseModel):
    session_id: str
    file_id: str
    file_name: str
    version: int = Field(gt=0)
    source_path: Path
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(ge=0)


class LegacyDocument(BaseModel):
    session_id: str
    file_id: str
    name: str
    versions: list[LegacyVersion] = Field(default_factory=list)


class ScanIssue(BaseModel):
    category: str
    path: str
    detail: str


class UnmigratedItem(BaseModel):
    category: Literal["messages", "plans", "assets", "pdf", "checkpoints"]
    path: str
    count: int = Field(ge=1)


class ImportReport(BaseModel):
    dry_run: bool = False
    created_documents: int = 0
    created_versions: int = 0
    skipped_documents: int = 0
    skipped_versions: int = 0
    corrupt_versions: int = 0
    missing_meta: int = 0
    hash_conflicts: int = 0
    unmigrated_count: int = 0
    imported: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    corrupt: list[str] = Field(default_factory=list)
    missing_meta_sessions: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    unmigrated: list[UnmigratedItem] = Field(default_factory=list)


class WorkspaceScan(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    workspace: Path
    documents: list[LegacyDocument] = Field(default_factory=list)
    corrupt_versions: list[ScanIssue] = Field(default_factory=list)
    missing_meta: list[str] = Field(default_factory=list)
    invalid_items: list[ScanIssue] = Field(default_factory=list)
    unmigrated: list[UnmigratedItem] = Field(default_factory=list)

    def to_report(self, *, dry_run: bool) -> ImportReport:
        versions = sum(len(document.versions) for document in self.documents)
        damaged = [*self.corrupt_versions, *self.invalid_items]
        return ImportReport(
            dry_run=dry_run,
            created_documents=len(self.documents) if dry_run else 0,
            created_versions=versions if dry_run else 0,
            corrupt_versions=len(damaged),
            missing_meta=len(self.missing_meta),
            unmigrated_count=sum(item.count for item in self.unmigrated),
            corrupt=[item.path for item in damaged],
            missing_meta_sessions=list(self.missing_meta),
            unmigrated=list(self.unmigrated),
        )


class ImportRequest(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    workspace: Path
    organization_id: UUID
    actor_user_id: UUID


__all__ = [
    "ImportReport", "ImportRequest", "LegacyDocument", "LegacyVersion",
    "ScanIssue", "UnmigratedItem", "WorkspaceScan",
]
