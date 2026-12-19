"""编辑器跨模块工作流的强类型契约。"""
from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class WorkflowKind(StrEnum):
    DOCUMENT_PIPELINE = "document_pipeline"
    KNOWLEDGE_INGEST = "knowledge_ingest"
    KNOWLEDGE_SEARCH = "knowledge_search"
    KNOWLEDGE_GENERATE = "knowledge_generate"
    TENDER_ANALYZE = "tender_analyze"
    TENDER_GENERATE = "tender_generate"


class WorkflowResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    message: str = Field(min_length=1)
    output_file_id: str | None = None
    output_version: int | None = Field(default=None, ge=1)


class WorkflowSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: Path
    name: str = Field(min_length=1)


__all__ = ["WorkflowKind", "WorkflowResult", "WorkflowSource"]
