"""DOCX 容器与下载文件名安全测试。"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from app.modules.documents.schemas import DocumentUploadLimits
from app.modules.documents.repository import idempotency_lock_key
from app.modules.documents.service import safe_download_filename, validate_docx

REQUIRED = (
    "[Content_Types].xml",
    "_rels/.rels",
    "word/document.xml",
)


def _archive(entries: tuple[tuple[str, bytes], ...]) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            archive.writestr(name, content)
    return stream.getvalue()


def _write(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / "sample.docx"
    path.write_bytes(content)
    return path


def test_validate_docx_accepts_required_safe_entries(tmp_path: Path) -> None:
    path = _write(tmp_path, _archive(tuple((name, b"safe") for name in REQUIRED)))
    validate_docx(path, DocumentUploadLimits())


@pytest.mark.parametrize(
    "content",
    [
        b"not-a-zip",
        _archive((("[Content_Types].xml", b"x"), ("_rels/.rels", b"x"))),
        _archive(tuple((name, b"x") for name in REQUIRED) + (("../escape.xml", b"x"),)),
        _archive(tuple((name, b"x") for name in REQUIRED) + (("/absolute.xml", b"x"),)),
    ],
)
def test_validate_docx_rejects_bad_missing_or_traversal_zip(
    tmp_path: Path, content: bytes
) -> None:
    with pytest.raises(ValueError):
        validate_docx(_write(tmp_path, content), DocumentUploadLimits())


def test_validate_docx_rejects_entry_count_and_zip_bomb_ratio(tmp_path: Path) -> None:
    content = _archive(
        tuple((name, b"x") for name in REQUIRED)
        + tuple((f"word/item-{index}.xml", b"A" * 20_000) for index in range(4))
    )
    limits = DocumentUploadLimits(max_entries=5, max_compression_ratio=5.0)
    with pytest.raises(ValueError):
        validate_docx(_write(tmp_path, content), limits)


def test_validate_docx_rejects_encrypted_entry_flag(tmp_path: Path) -> None:
    content = bytearray(_archive(tuple((name, b"safe") for name in REQUIRED)))
    local_flag = int.from_bytes(content[6:8], "little") | 0x1
    content[6:8] = local_flag.to_bytes(2, "little")
    central = content.find(b"PK\x01\x02")
    assert central >= 0
    central_flag = int.from_bytes(content[central + 8:central + 10], "little") | 0x1
    content[central + 8:central + 10] = central_flag.to_bytes(2, "little")
    with pytest.raises(ValueError):
        validate_docx(_write(tmp_path, bytes(content)), DocumentUploadLimits())


def test_safe_download_filename_uses_basename_and_removes_controls() -> None:
    assert safe_download_filename("../目录/报\x00告\r\n.docx") == "报告.docx"


def test_different_idempotency_scopes_have_different_signed_int64_keys() -> None:
    from uuid import UUID

    organization = UUID("00000000-0000-0000-0000-000000000801")
    space = UUID("00000000-0000-0000-0000-000000000803")
    user = UUID("00000000-0000-0000-0000-000000000802")
    first = idempotency_lock_key(organization, space, user, "first-key")
    second = idempotency_lock_key(organization, space, user, "second-key")
    assert first != second
    assert -(2**63) <= first < 2**63
    assert -(2**63) <= second < 2**63
