"""旧工作区到企业文档模型的事务导入器。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.types import DatabaseSessionFactory
from app.infrastructure.storage.port import ObjectStorage
from app.migrations.legacy_workspace.mapper import (
    document_idempotency_key, document_uuid, version_storage_key, version_uuid,
)
from app.migrations.legacy_workspace.scanner import scan_workspace
from app.migrations.legacy_workspace.schemas import ImportReport, ImportRequest, LegacyDocument
from app.modules.documents.models import Document, DocumentVersion
from app.modules.identity.models import User
from app.modules.spaces.models import Space, SpaceKind, SpaceMembership, SpaceRole

_SPACE_NAME = "历史导入"
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class LegacyWorkspaceImporter:
    def __init__(self, session_factory: DatabaseSessionFactory, storage: ObjectStorage) -> None:
        self._session_factory = session_factory
        self._storage = storage

    async def import_workspace(self, request: ImportRequest) -> ImportReport:
        scan = scan_workspace(request.workspace)
        report = scan.to_report(dry_run=False)
        space_id = await self._ensure_target(request)
        for document in scan.documents:
            await self._import_document(request, space_id, document, report)
        return report

    async def _ensure_target(self, request: ImportRequest) -> UUID:
        async with self._session_factory() as session, session.begin():
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"legacy-space:{request.organization_id}"},
            )
            actor = await session.scalar(select(User).where(User.id == request.actor_user_id))
            if actor is None or actor.organization_id != request.organization_id:
                raise ValueError("actor_user_id 不属于 organization_id")
            space = await session.scalar(select(Space).where(
                Space.organization_id == request.organization_id,
                Space.name == _SPACE_NAME,
            ).with_for_update())
            if space is None:
                space = Space(organization_id=request.organization_id, name=_SPACE_NAME, kind=SpaceKind.PROJECT)
                session.add(space)
                await session.flush()
            membership = await session.scalar(select(SpaceMembership).where(
                SpaceMembership.space_id == space.id,
                SpaceMembership.user_id == request.actor_user_id,
            ).with_for_update())
            if membership is None:
                session.add(SpaceMembership(space_id=space.id, user_id=request.actor_user_id, role=SpaceRole.MANAGER))
            else:
                membership.role = SpaceRole.MANAGER
            return space.id

    async def _import_document(self, request: ImportRequest, space_id: UUID, legacy: LegacyDocument, report: ImportReport) -> None:
        uploaded: list[str] = []
        try:
            async with self._session_factory() as session, session.begin():
                key = document_idempotency_key(legacy.session_id, legacy.file_id)
                await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})
                document = await session.scalar(select(Document).where(
                    Document.organization_id == request.organization_id,
                    Document.space_id == space_id,
                    Document.idempotency_key == key,
                ).with_for_update())
                if document is None:
                    document = Document(
                        id=document_uuid(legacy.session_id, legacy.file_id),
                        space_id=space_id, owner_user_id=request.actor_user_id,
                        organization_id=request.organization_id,
                        created_by_user_id=request.actor_user_id,
                        idempotency_key=key, title=legacy.name, status="active",
                    )
                    session.add(document)
                    await session.flush()
                    report.created_documents += 1
                else:
                    report.skipped_documents += 1
                await self._import_versions(session, request, document, legacy, report, uploaded)
        except BaseException:
            for object_key in uploaded:
                try:
                    await self._storage.delete_object(object_key)
                except BaseException:
                    pass
            raise

    async def _import_versions(self, session: AsyncSession, request: ImportRequest, document: Document, legacy: LegacyDocument, report: ImportReport, uploaded: list[str]) -> None:
        for source in legacy.versions:
            existing = await session.scalar(select(DocumentVersion).where(
                DocumentVersion.document_id == document.id,
                DocumentVersion.version_number == source.version,
            ).with_for_update())
            external_key = f"{legacy.session_id}/{legacy.file_id}/v{source.version}"
            if existing is not None:
                if existing.sha256 == source.sha256:
                    report.skipped_versions += 1
                    report.skipped.append(external_key)
                else:
                    report.hash_conflicts += 1
                    report.conflicts.append(external_key)
                continue
            object_key = version_storage_key(request.organization_id, source)
            existed = await self._storage.object_exists(object_key)
            await self._storage.upload_file(object_key, source.source_path, _DOCX_MIME)
            if not existed:
                uploaded.append(object_key)
            session.add(DocumentVersion(
                id=version_uuid(source), document_id=document.id,
                version_number=source.version, storage_key=object_key,
                created_by_user_id=request.actor_user_id,
                original_filename=legacy.name, content_type=_DOCX_MIME,
                size_bytes=source.size_bytes, sha256=source.sha256,
            ))
            report.created_versions += 1
            report.imported.append(external_key)


__all__ = ["LegacyWorkspaceImporter"]
