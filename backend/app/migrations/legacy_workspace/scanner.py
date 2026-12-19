"""不修改、不跟随越界符号链接的旧工作区扫描器。"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from pydantic import ValidationError

from app.models.store import SessionMeta
from app.modules.documents.schemas import DocumentUploadLimits
from app.modules.documents.service import validate_docx
from app.migrations.legacy_workspace.schemas import (
    LegacyDocument, LegacyVersion, ScanIssue, UnmigratedItem, WorkspaceScan,
)

_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
_VERSION = re.compile(r"v([1-9][0-9]*)\.docx")


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root)
        return True
    except (OSError, ValueError):
        return False


def _digest(path: Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _unmigrated(session_dir: Path, meta: SessionMeta) -> list[UnmigratedItem]:
    result: list[UnmigratedItem] = []
    for category, count in (("messages", len(meta.messages)), ("plans", len(meta.plans)), ("assets", len(meta.assets))):
        if count:
            result.append(UnmigratedItem(category=category, path=str(session_dir / "meta.json"), count=count))
    for category, pattern in (("plans", "plans/**/*"), ("pdf", "**/*.pdf"), ("checkpoints", "checkpoints/**/*")):
        count = sum(1 for item in session_dir.glob(pattern) if item.is_file())
        if count:
            result.append(UnmigratedItem(category=category, path=str(session_dir), count=count))
    return result


def scan_workspace(workspace: Path) -> WorkspaceScan:
    root = workspace.resolve()
    scan = WorkspaceScan(workspace=root)
    if not root.is_dir():
        return scan
    for session_dir in sorted(item for item in root.iterdir() if item.is_dir() and not item.is_symlink()):
        if not _ID.fullmatch(session_dir.name):
            scan.invalid_items.append(ScanIssue(category="invalid_session_id", path=str(session_dir), detail="会话 ID 非法"))
            continue
        meta_path = session_dir / "meta.json"
        if not meta_path.is_file() or meta_path.is_symlink():
            scan.missing_meta.append(session_dir.name)
            continue
        try:
            meta = SessionMeta.model_validate_json(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValidationError, ValueError) as exc:
            scan.invalid_items.append(ScanIssue(category="invalid_meta", path=str(meta_path), detail=str(exc)))
            continue
        if meta.session_id != session_dir.name or not _ID.fullmatch(meta.session_id):
            scan.invalid_items.append(ScanIssue(category="session_mismatch", path=str(meta_path), detail="目录与 meta 会话 ID 不一致"))
            continue
        scan.unmigrated.extend(_unmigrated(session_dir, meta))
        for file_meta in meta.files:
            if not _ID.fullmatch(file_meta.file_id):
                scan.invalid_items.append(ScanIssue(category="invalid_file_id", path=str(meta_path), detail=file_meta.file_id))
                continue
            file_dir = session_dir / file_meta.file_id
            versions: list[LegacyVersion] = []
            for version_meta in sorted(file_meta.versions, key=lambda item: item.version):
                path = file_dir / f"v{version_meta.version}.docx"
                if not _VERSION.fullmatch(path.name) or not path.is_file() or path.is_symlink() or not _inside(root, path):
                    scan.corrupt_versions.append(ScanIssue(category="missing_version", path=str(path), detail="版本缺失或越界"))
                    continue
                try:
                    validate_docx(path, DocumentUploadLimits())
                    digest, size = _digest(path)
                except (OSError, ValueError) as exc:
                    scan.corrupt_versions.append(ScanIssue(category="corrupt_docx", path=str(path), detail=str(exc)))
                    continue
                versions.append(LegacyVersion(session_id=meta.session_id, file_id=file_meta.file_id, file_name=file_meta.name, version=version_meta.version, source_path=path, sha256=digest, size_bytes=size))
            if versions:
                scan.documents.append(LegacyDocument(session_id=meta.session_id, file_id=file_meta.file_id, name=file_meta.name, versions=versions))
    return scan


__all__ = ["scan_workspace"]
