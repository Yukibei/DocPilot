"""旧工作区只读迁移集成测试。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import zipfile
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.infrastructure.storage.filesystem import FilesystemObjectStorage
from app.migrations.legacy_workspace.importer import LegacyWorkspaceImporter
from app.migrations.legacy_workspace.report import write_report
from app.migrations.legacy_workspace.scanner import scan_workspace
from app.migrations.legacy_workspace.schemas import ImportRequest
from app.modules.documents.models import Document, DocumentVersion

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)

ROOT = Path(__file__).resolve().parents[4]
ORG = UUID("00000000-0000-0000-0000-000000001401")
USER = UUID("00000000-0000-0000-0000-000000001402")


def _docx(path: Path, marker: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("_rels/.rels", "<Relationships/>")
        archive.writestr("word/document.xml", f"<document>{marker}</document>")


def _meta(root: Path, session: str, files: list[tuple[str, str, list[int]]]) -> None:
    payload = {
        "session_id": session,
        "files": [
            {
                "file_id": file_id,
                "name": name,
                "current_version": versions[-1],
                "versions": [
                    {"version": version, "note": "历史", "ts": float(version)}
                    for version in versions
                ],
            }
            for file_id, name, versions in files
        ],
        "assets": [{"asset_id": "a_1", "kind": "image", "name": "图.png", "content_type": "image/png", "size": 1, "extension": ".png"}],
        "messages": [{"message_id": "m_1", "role": "user", "content": "旧消息", "ts": 1.0}],
        "plans": [],
    }
    (root / session).mkdir(parents=True, exist_ok=True)
    (root / session / "meta.json").write_text(json.dumps(payload), encoding="utf-8")


def _sha256_tree(root: Path) -> tuple[tuple[str, str], ...]:
    return tuple(
        (str(path.relative_to(root)).replace("\\", "/"), hashlib.sha256(path.read_bytes()).hexdigest())
        for path in sorted(item for item in root.rglob("*") if item.is_file())
    )


async def _prepare_database() -> async_sessionmaker:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.begin() as connection:
        await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
        await connection.execute(text("INSERT INTO organizations(id,name,slug) VALUES (:id,'迁移测试','legacy-import-test')"), {"id": ORG})
        await connection.execute(text("INSERT INTO users(id,organization_id,email,display_name,status) VALUES (:id,:org,'legacy@example.test','迁移用户','active')"), {"id": USER, "org": ORG})
    return async_sessionmaker(engine, expire_on_commit=False)


async def _cleanup(factory: async_sessionmaker) -> None:
    engine = factory.kw["bind"]
    async with engine.begin() as connection:
        await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
    await engine.dispose()


def test_import_is_idempotent_preserves_source_and_maps_versions(tmp_path: Path) -> None:
    workspace, objects = tmp_path / "workspace", tmp_path / "objects"
    _meta(workspace, "s_alpha", [("f_report", "报告.docx", [1, 2])])
    _docx(workspace / "s_alpha/f_report/v1.docx", "v1")
    _docx(workspace / "s_alpha/f_report/v2.docx", "v2")
    before = _sha256_tree(workspace)

    async def scenario() -> None:
        factory = await _prepare_database()
        try:
            importer = LegacyWorkspaceImporter(factory, FilesystemObjectStorage(objects))
            request = ImportRequest(workspace=workspace, organization_id=ORG, actor_user_id=USER)
            first = await importer.import_workspace(request)
            second = await importer.import_workspace(request)
            assert (first.created_documents, first.created_versions) == (1, 2)
            assert second.created_documents == 0
            assert second.skipped_versions == first.created_versions
            async with factory() as session:
                document = (await session.scalars(select(Document).where(Document.idempotency_key == "legacy:s_alpha:f_report"))).one()
                versions = list(await session.scalars(select(DocumentVersion).where(DocumentVersion.document_id == document.id).order_by(DocumentVersion.version_number)))
            assert document.title == "报告.docx"
            assert [item.version_number for item in versions] == [1, 2]
            assert all(f"s_alpha/f_report/v{item.version_number}/{item.sha256}" in item.storage_key for item in versions)
            assert all((objects / item.storage_key).read_bytes() == (workspace / f"s_alpha/f_report/v{item.version_number}.docx").read_bytes() for item in versions)
        finally:
            await _cleanup(factory)

    asyncio.run(scenario())
    assert _sha256_tree(workspace) == before


def test_scan_reports_damage_missing_meta_conflict_and_unmigrated(tmp_path: Path) -> None:
    workspace, objects = tmp_path / "workspace", tmp_path / "objects"
    _meta(workspace, "s_beta", [("f_bad", "坏文档.docx", [1])])
    (workspace / "s_beta/f_bad").mkdir(parents=True)
    (workspace / "s_beta/f_bad/v1.docx").write_bytes(b"broken")
    (workspace / "s_beta/f_bad/v1.pdf").write_bytes(b"pdf")
    (workspace / "s_beta/checkpoints").mkdir()
    (workspace / "s_beta/checkpoints/state.json").write_text("{}", encoding="utf-8")
    (workspace / "s_beta/plans").mkdir()
    (workspace / "s_beta/plans/plan.json").write_text("{}", encoding="utf-8")
    (workspace / "s_missing/f_orphan").mkdir(parents=True)
    _docx(workspace / "s_missing/f_orphan/v1.docx", "orphan")
    scan = scan_workspace(workspace)
    assert len(scan.corrupt_versions) == 1
    assert scan.missing_meta == ["s_missing"]
    assert {item.category for item in scan.unmigrated} >= {"messages", "assets", "pdf", "checkpoints"}

    async def scenario() -> None:
        factory = await _prepare_database()
        try:
            importer = LegacyWorkspaceImporter(factory, FilesystemObjectStorage(objects))
            request = ImportRequest(workspace=workspace, organization_id=ORG, actor_user_id=USER)
            first = await importer.import_workspace(request)
            _docx(workspace / "s_beta/f_bad/v1.docx", "repaired")
            accepted = await importer.import_workspace(request)
            _docx(workspace / "s_beta/f_bad/v1.docx", "changed")
            conflict = await importer.import_workspace(request)
            assert first.corrupt_versions == 1
            assert accepted.created_versions == 1
            assert conflict.hash_conflicts == 1
        finally:
            await _cleanup(factory)

    asyncio.run(scenario())


def test_dry_run_and_chinese_reports_do_not_write_database(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    _meta(workspace, "s_dry", [("f_dry", "预演.docx", [1])])
    _docx(workspace / "s_dry/f_dry/v1.docx", "dry")
    report = scan_workspace(workspace).to_report(dry_run=True)
    json_path, markdown_path = write_report(report, tmp_path / "logs")
    assert json.loads(json_path.read_text(encoding="utf-8"))["dry_run"] is True
    assert "旧工作区迁移报告" in markdown_path.read_text(encoding="utf-8")
    result = subprocess.run(
        ["bash", "scripts/backend/db/import-legacy-workspace.sh", "--dry-run", str(workspace)],
        cwd=ROOT, text=True, encoding="utf-8", errors="replace", capture_output=True,
        env={key: value for key, value in os.environ.items() if key != "DATABASE_URL"}, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (ROOT / "logs/legacy-import-report.json").is_file()
    assert "旧工作区迁移报告" in (ROOT / "logs/legacy-import-report.md").read_text(encoding="utf-8")
    assert not (tmp_path / "objects").exists()
