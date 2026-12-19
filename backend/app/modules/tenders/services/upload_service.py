"""招标来源文件上传、校验、幂等与对象存储补偿。"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.storage.keys import temporary_tender_key, tender_source_key
from app.infrastructure.storage.port import ObjectStorage
from app.modules.tasks.payloads import StorageCleanupPayload
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tenders.persistence.project_models import TenderProject
from app.modules.tenders.persistence.project_repository import TenderProjectRepository
from app.modules.tenders.services.source.normalizer import (
    TenderSourceError,
    content_type_for,
    safe_source_filename,
    source_suffix,
    validate_source,
)

_LOG = logging.getLogger(__name__)


class TenderUploadService:
    def __init__(
        self,
        session: AsyncSession,
        repository: TenderProjectRepository,
        storage: ObjectStorage,
        max_bytes: int,
        max_pages: int,
    ) -> None:
        self._session = session
        self._repository = repository
        self._storage = storage
        self._max_bytes = max_bytes
        self._max_pages = max_pages

    async def upload(
        self,
        *,
        organization_id: UUID,
        space_id: UUID,
        user_id: UUID,
        title: str,
        upload: UploadFile,
        idempotency_key: str,
    ) -> TenderProject:
        try:
            filename = safe_source_filename(upload.filename or "source.pdf")
            content_type = content_type_for(filename)
        except TenderSourceError as exc:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc
        await self._repository.acquire_idempotency_lock(
            organization_id, space_id, user_id, idempotency_key
        )
        existing = await self._repository.idempotent_project(
            organization_id, space_id, user_id, idempotency_key
        )
        if existing is not None:
            await upload.close()
            return existing

        project_id = uuid4()
        temporary_key = temporary_tender_key(organization_id)
        final_key = tender_source_key(organization_id, space_id, project_id)
        temporary_path: Path | None = None
        digest = hashlib.sha256()
        size = 0
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=source_suffix(filename)) as stream:
                temporary_path = Path(stream.name)
                while chunk := await upload.read(1024 * 1024):
                    size += len(chunk)
                    if size > self._max_bytes:
                        raise HTTPException(
                            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "招标文件过大"
                        )
                    digest.update(chunk)
                    stream.write(chunk)
            try:
                await asyncio.to_thread(
                    validate_source, temporary_path, max_pages=self._max_pages
                )
            except TenderSourceError as exc:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)
                ) from exc
            await self._storage.upload_file(temporary_key, temporary_path, content_type)
            project = await self._repository.create_uploaded(
                project_id=project_id,
                organization_id=organization_id,
                space_id=space_id,
                user_id=user_id,
                title=title.strip() or filename,
                filename=filename,
                content_type=content_type,
                storage_key=final_key,
                size_bytes=size,
                sha256=digest.hexdigest(),
                idempotency_key=idempotency_key,
            )
            await self._storage.copy_object(temporary_key, final_key)
            await self._repository.commit()
            await self._delete_or_record(
                organization_id, user_id, temporary_key, "post_commit_temp_delete"
            )
            return project
        except BaseException:
            await self._repository.rollback()
            for key in (temporary_key, final_key):
                await self._delete_or_record(
                    organization_id, user_id, key, "upload_compensation_delete"
                )
            raise
        finally:
            await upload.close()
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass

    async def _delete_or_record(
        self, organization_id: UUID, user_id: UUID, key: str, reason: str
    ) -> None:
        try:
            await self._storage.delete_object(key)
        except BaseException:
            _LOG.exception("招标上传对象清理失败，登记补偿任务：key=%s", key)
            try:
                await TaskRepository(self._session).create(
                    organization_id,
                    user_id,
                    None,
                    StorageCleanupPayload(
                        organization_id=organization_id,
                        actor_user_id=user_id,
                        object_key=key,
                        reason=reason,
                    ),
                    max_retries=3,
                )
                await self._session.commit()
            except BaseException:
                await self._session.rollback()
                _LOG.exception("招标上传对象补偿任务登记失败：key=%s", key)


__all__ = ["TenderUploadService"]
