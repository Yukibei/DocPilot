"""招标演示预览服务契约测试。"""
from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException, UploadFile

from app.modules.tenders.preview.models import (
    PreviewDocumentKind,
    PreviewDocumentSpec,
    PreviewTaskStatus,
)
from app.modules.tenders.preview.service import TenderPreviewService


def _documents(tmp_path: Path) -> tuple[PreviewDocumentSpec, ...]:
    items: list[PreviewDocumentSpec] = []
    for kind in PreviewDocumentKind:
        path = tmp_path / f"{kind.value}.docx"
        path.write_bytes(b"word-preview")
        items.append(PreviewDocumentSpec(kind, path.name, path))
    return tuple(items)


def _upload(content: bytes, filename: str = "招标文件正文.pdf") -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content))


@pytest.mark.anyio
async def test_preview_accepts_exact_pdf_and_finishes_after_delay(tmp_path: Path) -> None:
    content = b"%PDF-1.7\nverified tender"
    service = TenderPreviewService(
        max_bytes=1024,
        duration_seconds=12,
        documents=_documents(tmp_path),
        expected_sha256=hashlib.sha256(content).hexdigest(),
    )
    organization_id, space_id, user_id = uuid4(), uuid4(), uuid4()

    task = await service.create(
        organization_id=organization_id,
        space_id=space_id,
        user_id=user_id,
        title=" 预览任务 ",
        upload=_upload(content),
    )

    assert task.title == "预览任务"
    assert service.status(task) is PreviewTaskStatus.PROCESSING
    finished_at = task.created_at + timedelta(seconds=12)
    assert service.progress(task, finished_at) == 100
    finished_task = replace(task, created_at=task.created_at - timedelta(seconds=12))
    assert len(service.available_documents(finished_task)) == 3
    assert service.document(finished_task, PreviewDocumentKind.BID_DRAFT).path.is_file()


@pytest.mark.anyio
async def test_preview_releases_one_document_per_interval(tmp_path: Path) -> None:
    content = b"%PDF-1.7\nstaggered"
    service = TenderPreviewService(
        max_bytes=1024,
        duration_seconds=90,
        documents=_documents(tmp_path),
        expected_sha256=hashlib.sha256(content).hexdigest(),
    )
    task = await service.create(
        organization_id=uuid4(), space_id=uuid4(), user_id=uuid4(),
        title="分批释放", upload=_upload(content),
    )

    assert service.available_documents(task) == ()
    first = replace(task, created_at=task.created_at - timedelta(seconds=30))
    second = replace(task, created_at=task.created_at - timedelta(seconds=60))
    finished = replace(task, created_at=task.created_at - timedelta(seconds=90))
    assert len(service.available_documents(first)) == 1
    assert len(service.available_documents(second)) == 2
    assert len(service.available_documents(finished)) == 3


@pytest.mark.anyio
async def test_preview_rejects_other_pdf_without_reusing_results(tmp_path: Path) -> None:
    content = b"%PDF-1.7\nother tender"
    service = TenderPreviewService(
        max_bytes=1024,
        documents=_documents(tmp_path),
        expected_sha256="0" * 64,
    )

    with pytest.raises(HTTPException) as raised:
        await service.create(
            organization_id=uuid4(),
            space_id=uuid4(),
            user_id=uuid4(),
            title="其他文件",
            upload=_upload(content),
        )

    assert raised.value.status_code == 422
    assert "文件校验未通过" in raised.value.detail


@pytest.mark.anyio
async def test_preview_isolated_by_organization_space_and_user(tmp_path: Path) -> None:
    content = b"%PDF-1.7\nisolated"
    organization_id, space_id, user_id = uuid4(), uuid4(), uuid4()
    service = TenderPreviewService(
        max_bytes=1024,
        documents=_documents(tmp_path),
        expected_sha256=hashlib.sha256(content).hexdigest(),
    )
    task = await service.create(
        organization_id=organization_id,
        space_id=space_id,
        user_id=user_id,
        title="隔离测试",
        upload=_upload(content),
    )

    assert service.get_visible(task.id, organization_id, space_id, user_id) is task
    with pytest.raises(HTTPException) as raised:
        service.get_visible(task.id, organization_id, space_id, uuid4())
    assert raised.value.status_code == 404


def test_preview_document_is_locked_until_task_finishes(tmp_path: Path) -> None:
    service = TenderPreviewService(
        max_bytes=1024,
        duration_seconds=60,
        documents=_documents(tmp_path),
    )
    from app.modules.tenders.preview.models import PreviewTask

    task = PreviewTask(
        id=uuid4(),
        organization_id=uuid4(),
        space_id=uuid4(),
        user_id=uuid4(),
        title="等待中",
        source_filename="source.pdf",
        source_size_bytes=10,
        source_sha256="0" * 64,
        created_at=datetime.now(UTC),
    )

    with pytest.raises(HTTPException) as raised:
        service.document(task, PreviewDocumentKind.MANDATORY_CLAUSES)
    assert raised.value.status_code == 409


def test_preview_default_schedule_releases_within_random_interval(tmp_path: Path) -> None:
    service = TenderPreviewService(max_bytes=1024, documents=_documents(tmp_path))
    from app.modules.tenders.preview.models import PreviewTask

    task = PreviewTask(
        id=uuid4(), organization_id=uuid4(), space_id=uuid4(), user_id=uuid4(),
        title="六分钟预览", source_filename="source.pdf", source_size_bytes=10,
        source_sha256="0" * 64, created_at=datetime.now(UTC) - timedelta(seconds=121),
    )

    elapsed, duration, next_release = service.timing(task)
    assert 300 <= duration <= 450
    assert len(service.available_documents(task)) == 1
    assert elapsed >= 100
    assert next_release is not None and 0 < next_release <= 150
