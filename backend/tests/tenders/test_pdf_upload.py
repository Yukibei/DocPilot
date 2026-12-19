from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfWriter

from app.infrastructure.storage.keys import (
    temporary_tender_key,
    tender_snapshot_key,
    tender_source_key,
)
from app.modules.tasks.payloads import TASK_PAYLOAD_ADAPTER, TenderAnalyzePayload
from app.modules.tenders.services.pdf_parser import TenderPdfError, inspect_pdf
from app.modules.tenders.services.upload_service import safe_pdf_filename
from uuid import UUID


def _blank_pdf(path: Path, pages: int) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=595, height=842)
    with path.open("wb") as stream:
        writer.write(stream)
    return path


def test_pdf_inspection_reports_page_count(tmp_path: Path) -> None:
    path = _blank_pdf(tmp_path / "source.pdf", 3)

    assert inspect_pdf(path, max_pages=10) == 3


def test_pdf_inspection_rejects_page_limit(tmp_path: Path) -> None:
    path = _blank_pdf(tmp_path / "source.pdf", 2)

    with pytest.raises(TenderPdfError, match="页数超过限制"):
        inspect_pdf(path, max_pages=1)


def test_pdf_inspection_rejects_fake_extension(tmp_path: Path) -> None:
    path = tmp_path / "fake.pdf"
    path.write_text("not-pdf", encoding="utf-8")

    with pytest.raises(TenderPdfError, match="文件头不是有效 PDF"):
        inspect_pdf(path)


def test_safe_pdf_filename_removes_path_and_control_characters() -> None:
    assert safe_pdf_filename("../资料/招标\x00文件") == "招标文件.pdf"


def test_tender_task_payload_is_discriminated() -> None:
    project_id = UUID("00000000-0000-0000-0000-000000000123")

    payload = TASK_PAYLOAD_ADAPTER.validate_python({
        "kind": "tender.analyze",
        "project_id": str(project_id),
    })

    assert isinstance(payload, TenderAnalyzePayload)
    assert payload.project_id == project_id


def test_tender_storage_keys_are_tenant_scoped() -> None:
    organization_id = UUID("00000000-0000-0000-0000-000000000101")
    space_id = UUID("00000000-0000-0000-0000-000000000102")
    project_id = UUID("00000000-0000-0000-0000-000000000103")

    prefix = f"org/{organization_id}/space/{space_id}/tender/{project_id}/"
    assert tender_source_key(organization_id, space_id, project_id).startswith(prefix)
    assert tender_snapshot_key(organization_id, space_id, project_id, 2).startswith(prefix)
    assert temporary_tender_key(organization_id).startswith(f"org/{organization_id}/tmp/")
