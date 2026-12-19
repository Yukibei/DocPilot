"""旧外部键到现有模型字段的确定性映射。"""
from __future__ import annotations

from uuid import UUID, uuid5

from app.migrations.legacy_workspace.schemas import LegacyVersion

_NAMESPACE = UUID("7647cbf7-6475-4fde-953d-c075d7897f3f")


def document_idempotency_key(session_id: str, file_id: str) -> str:
    return f"legacy:{session_id}:{file_id}"


def document_uuid(session_id: str, file_id: str) -> UUID:
    return uuid5(_NAMESPACE, document_idempotency_key(session_id, file_id))


def version_uuid(version: LegacyVersion) -> UUID:
    return uuid5(
        _NAMESPACE,
        f"{document_idempotency_key(version.session_id, version.file_id)}:v{version.version}:{version.sha256}",
    )


def version_storage_key(organization_id: UUID, version: LegacyVersion) -> str:
    return (
        f"org/{organization_id}/legacy/{version.session_id}/{version.file_id}/"
        f"v{version.version}/{version.sha256}/source.docx"
    )


__all__ = ["document_idempotency_key", "document_uuid", "version_storage_key", "version_uuid"]
