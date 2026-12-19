"""文档元数据仓储与事务边界。"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.models import Document, DocumentVersion
from app.infrastructure.database.locks import advisory_lock_key
from app.modules.documents.schemas import StorageCleanupPayload
from app.modules.organizations.repository import OrganizationRepository
from app.modules.organizations.models import DepartmentMembership, DepartmentRoleBinding, UserRoleBinding
from app.modules.spaces.models import Space, SpaceMembership


def idempotency_lock_key(
    organization_id: UUID, space_id: UUID, user_id: UUID, key: str
) -> int:
    return advisory_lock_key(organization_id, space_id, user_id, key)


@dataclass(frozen=True, slots=True)
class StoredVersion:
    document_id: UUID
    version_id: UUID
    storage_key: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def acquire_idempotency_lock(
        self, organization_id: UUID, space_id: UUID, user_id: UUID, key: str
    ) -> None:
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": idempotency_lock_key(organization_id, space_id, user_id, key)},
        )

    async def create_version_one(
        self, *, document_id: UUID, version_id: UUID, space_id: UUID,
        organization_id: UUID, user_id: UUID, idempotency_key: str,
        title: str, storage_key: str, filename: str,
        content_type: str, size_bytes: int, sha256: str,
    ) -> StoredVersion:
        self._session.add(Document(
            id=document_id, space_id=space_id, owner_user_id=user_id,
            organization_id=organization_id, created_by_user_id=user_id,
            idempotency_key=idempotency_key, title=title, status="active",
        ))
        self._session.add(DocumentVersion(
            id=version_id, document_id=document_id, version_number=1,
            storage_key=storage_key, created_by_user_id=user_id,
            original_filename=filename, content_type=content_type,
            size_bytes=size_bytes, sha256=sha256,
        ))
        await self._session.flush()
        return StoredVersion(
            document_id, version_id, storage_key, filename,
            content_type, size_bytes, sha256,
        )

    async def idempotent_version(
        self, organization_id: UUID, space_id: UUID, user_id: UUID, key: str
    ) -> StoredVersion | None:
        statement = (
            select(Document, DocumentVersion)
            .join(DocumentVersion, DocumentVersion.document_id == Document.id)
            .where(
                Document.organization_id == organization_id,
                Document.space_id == space_id,
                Document.created_by_user_id == user_id,
                Document.idempotency_key == key,
                DocumentVersion.version_number == 1,
            )
        )
        item = (await self._session.execute(statement)).one_or_none()
        return self._stored(item) if item else None

    @staticmethod
    def _stored(item: tuple[Document, DocumentVersion]) -> StoredVersion:
        document, version = item
        return StoredVersion(
            document.id, version.id, version.storage_key,
            version.original_filename or "source.docx",
            version.content_type or "application/octet-stream",
            int(version.size_bytes or 0), version.sha256 or "",
        )

    async def version(
        self, *, space_id: UUID, document_id: UUID, version_number: int
    ) -> StoredVersion | None:
        statement = (
            select(Document, DocumentVersion)
            .join(DocumentVersion, DocumentVersion.document_id == Document.id)
            .where(
                Document.id == document_id,
                Document.space_id == space_id,
                Document.status == "active",
                DocumentVersion.version_number == version_number,
            )
        )
        item = (await self._session.execute(statement)).one_or_none()
        if item is None:
            return None
        return self._stored(item)

    async def lock_upload_authorization(
        self, organization_id: UUID, space_id: UUID, user_id: UUID
    ) -> tuple[bool, bool]:
        direct = await self._session.scalar(
            select(SpaceMembership.id).where(
                SpaceMembership.space_id == space_id,
                SpaceMembership.user_id == user_id,
            ).with_for_update(key_share=True)
        )
        inherited = await self._session.scalar(
            select(DepartmentMembership.id)
            .join(Space, Space.department_id == DepartmentMembership.department_id)
            .where(
                Space.id == space_id, Space.organization_id == organization_id,
                DepartmentMembership.user_id == user_id,
            ).with_for_update(key_share=True)
        )
        has_space = direct is not None or inherited is not None
        if not has_space:
            return False, False
        await self._session.scalars(
            select(UserRoleBinding.id).where(UserRoleBinding.user_id == user_id).with_for_update(key_share=True)
        )
        await self._session.scalars(
            select(DepartmentRoleBinding.id)
            .join(DepartmentMembership, DepartmentMembership.department_id == DepartmentRoleBinding.department_id)
            .where(DepartmentMembership.user_id == user_id)
            .with_for_update(key_share=True)
        )
        codes = await OrganizationRepository(self._session).permission_codes_for_user(
            organization_id, user_id
        )
        return True, "document.edit" in codes

    async def record_cleanup(self, payload: StorageCleanupPayload) -> None:
        serialized = payload.model_dump_json()
        task_id = await self._session.scalar(
            text(
                "INSERT INTO tasks(organization_id,actor_user_id,task_type,payload) "
                "VALUES (:organization_id,:actor_user_id,'storage.cleanup',CAST(:payload AS jsonb)) RETURNING id"
            ),
            {
                "organization_id": payload.organization_id,
                "actor_user_id": payload.actor_user_id,
                "payload": serialized,
            },
        )
        await self._session.execute(
            text(
                "INSERT INTO task_outbox(task_id,event_type,payload) "
                "VALUES (:task_id,'storage.cleanup.requested',CAST(:payload AS jsonb))"
            ),
            {"task_id": task_id, "payload": serialized},
        )
        await self._session.commit()

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()


__all__ = ["DocumentRepository", "StoredVersion", "idempotency_lock_key"]
