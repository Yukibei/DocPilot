"""文档源文件上传、提交与下载服务。"""
from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status

from app.infrastructure.storage.keys import document_source_key, temporary_document_key
from app.infrastructure.storage.port import ObjectStorage
from app.modules.documents.repository import DocumentRepository, StoredVersion
from app.modules.documents.schemas import DocumentUploadLimits, StorageCleanupPayload

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
REQUIRED_DOCX_ENTRIES = frozenset({"[Content_Types].xml", "_rels/.rels", "word/document.xml"})
_LOG = logging.getLogger(__name__)


def safe_download_filename(filename: str) -> str:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(character for character in basename if ord(character) >= 32 and ord(character) != 127)
    return (cleaned.strip() or "source.docx")[:200]


def validate_docx(path: Path, limits: DocumentUploadLimits) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > limits.max_entries:
                raise ValueError("DOCX 条目过多")
            names: set[str] = set()
            total = 0
            for entry in entries:
                name = entry.filename.replace("\\", "/")
                pure = PurePosixPath(name)
                if pure.is_absolute() or ".." in pure.parts or name.startswith("/"):
                    raise ValueError("DOCX 包含越界路径")
                if entry.flag_bits & 0x1:
                    raise ValueError("DOCX 不允许加密条目")
                if entry.file_size > limits.max_entry_uncompressed:
                    raise ValueError("DOCX 单条目过大")
                total += entry.file_size
                if total > limits.max_total_uncompressed:
                    raise ValueError("DOCX 解压总量过大")
                compressed = max(entry.compress_size, 1)
                if entry.file_size / compressed > limits.max_compression_ratio:
                    raise ValueError("DOCX 压缩比异常")
                names.add(name)
            if not REQUIRED_DOCX_ENTRIES <= names:
                raise ValueError("DOCX 缺少必需部件")
            for name in REQUIRED_DOCX_ENTRIES:
                archive.read(name)
    except (zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError("DOCX ZIP 结构无效") from exc


class DocumentService:
    def __init__(
        self, repository: DocumentRepository, storage: ObjectStorage, max_bytes: int
    ) -> None:
        self._repository = repository
        self._storage = storage
        self._max_bytes = max_bytes

    async def upload_version_one(
        self, *, organization_id: UUID, space_id: UUID, user_id: UUID,
        title: str, upload: UploadFile, idempotency_key: str,
    ) -> StoredVersion:
        if upload.content_type != DOCX_MIME:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "仅支持 DOCX")
        filename = safe_download_filename(upload.filename or "source.docx")
        await self._repository.acquire_idempotency_lock(
            organization_id, space_id, user_id, idempotency_key
        )
        existing = await self._repository.idempotent_version(
            organization_id, space_id, user_id, idempotency_key
        )
        if existing is not None:
            visible, permitted = await self._repository.lock_upload_authorization(
                organization_id, space_id, user_id
            )
            if not visible:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "空间不存在")
            if not permitted:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")
            return existing
        digest = hashlib.sha256()
        size = 0
        temporary_path: Path | None = None
        temporary_key = temporary_document_key()
        document_id, version_id = uuid4(), uuid4()
        final_key = document_source_key(organization_id, space_id, document_id, 1)
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as stream:
                temporary_path = Path(stream.name)
                while chunk := await upload.read(1024 * 1024):
                    size += len(chunk)
                    if size > self._max_bytes:
                        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "文件过大")
                    digest.update(chunk)
                    stream.write(chunk)
            try:
                validate_docx(temporary_path, DocumentUploadLimits())
            except ValueError as exc:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "DOCX 文件无效")
            await self._storage.upload_file(temporary_key, temporary_path, DOCX_MIME)
            visible, permitted = await self._repository.lock_upload_authorization(
                organization_id, space_id, user_id
            )
            if not visible:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "空间不存在")
            if not permitted:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")
            version = await self._repository.create_version_one(
                document_id=document_id, version_id=version_id, space_id=space_id,
                organization_id=organization_id, user_id=user_id,
                idempotency_key=idempotency_key, title=title.strip() or filename,
                storage_key=final_key, filename=filename, content_type=DOCX_MIME,
                size_bytes=size, sha256=digest.hexdigest(),
            )
            await self._storage.copy_object(temporary_key, final_key)
            await self._repository.commit()
            try:
                await self._storage.delete_object(temporary_key)
            except BaseException:
                await self._record_cleanup(
                    organization_id, user_id, temporary_key, "post_commit_temp_delete"
                )
            return version
        except BaseException:
            await self._repository.rollback()
            for key in (temporary_key, final_key):
                try:
                    await self._storage.delete_object(key)
                except BaseException:
                    await self._record_cleanup(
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

    async def _record_cleanup(
        self, organization_id: UUID, user_id: UUID, key: str, reason: str
    ) -> None:
        _LOG.warning("对象清理失败，已登记补偿任务：key=%s reason=%s", key, reason)
        try:
            await self._repository.record_cleanup(StorageCleanupPayload(
                organization_id=organization_id,
                actor_user_id=user_id,
                object_key=key,
                reason=reason,
            ))
        except BaseException:
            _LOG.exception("对象清理任务登记失败：key=%s", key)

    async def version(
        self, *, space_id: UUID, document_id: UUID, version_number: int
    ) -> StoredVersion:
        version = await self._repository.version(
            space_id=space_id, document_id=document_id, version_number=version_number
        )
        if version is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "文档版本不存在")
        return version


__all__ = ["DOCX_MIME", "DocumentService", "safe_download_filename", "validate_docx"]
