"""隔离的文档对象键生成器。"""
from __future__ import annotations

from uuid import UUID, uuid4


def _safe_suffix(suffix: str) -> str:
    value = suffix.lower().lstrip(".")
    if not value.isalnum():
        raise ValueError("文件扩展名无效")
    return value


def _safe_artifact_type(artifact_type: str) -> str:
    value = artifact_type.strip().lower()
    if not value.replace("_", "").isalnum():
        raise ValueError("产物类型无效")
    return value


def document_source_key(
    organization_id: UUID, space_id: UUID, document_id: UUID, version_number: int
) -> str:
    if version_number < 1:
        raise ValueError("版本号必须为正整数")
    return (
        f"org/{organization_id}/space/{space_id}/document/{document_id}/"
        f"version/{version_number}/source.docx"
    )


def temporary_document_key() -> str:
    return f"tmp/documents/{uuid4()}.docx"


def tender_source_key(
    organization_id: UUID, space_id: UUID, project_id: UUID
) -> str:
    return f"org/{organization_id}/space/{space_id}/tender/{project_id}/source.pdf"


def temporary_tender_key(organization_id: UUID) -> str:
    return f"org/{organization_id}/tmp/tenders/{uuid4()}.pdf"


def tender_snapshot_key(
    organization_id: UUID, space_id: UUID, project_id: UUID, version: int
) -> str:
    if version < 1:
        raise ValueError("分析快照版本必须为正整数")
    return (
        f"org/{organization_id}/space/{space_id}/tender/{project_id}/"
        f"analysis/v{version}/snapshot.json"
    )


def tender_artifact_key(
    organization_id: UUID,
    space_id: UUID,
    project_id: UUID,
    artifact_type: str,
    version: int,
    suffix: str,
) -> str:
    if version < 1:
        raise ValueError("产物版本必须为正整数")
    safe_suffix = _safe_suffix(suffix)
    safe_type = _safe_artifact_type(artifact_type)
    return (
        f"org/{organization_id}/space/{space_id}/tender/{project_id}/"
        f"artifacts/{safe_type}/v{version}/artifact.{safe_suffix}"
    )


def cad_source_key(
    organization_id: UUID,
    space_id: UUID,
    document_id: UUID,
    version: int,
    suffix: str,
) -> str:
    if version < 1:
        raise ValueError("CAD 来源版本必须为正整数")
    return (
        f"org/{organization_id}/space/{space_id}/cad/{document_id}/"
        f"source/v{version}/source.{_safe_suffix(suffix)}"
    )


def cad_artifact_key(
    organization_id: UUID,
    space_id: UUID,
    document_id: UUID,
    analysis_version: int,
    artifact_type: str,
    suffix: str,
) -> str:
    if analysis_version < 1:
        raise ValueError("CAD 分析版本必须为正整数")
    return (
        f"org/{organization_id}/space/{space_id}/cad/{document_id}/"
        f"analysis/v{analysis_version}/artifacts/"
        f"{_safe_artifact_type(artifact_type)}.{_safe_suffix(suffix)}"
    )


__all__ = [
    "cad_artifact_key",
    "cad_source_key",
    "document_source_key",
    "temporary_document_key",
    "temporary_tender_key",
    "tender_artifact_key",
    "tender_snapshot_key",
    "tender_source_key",
]
