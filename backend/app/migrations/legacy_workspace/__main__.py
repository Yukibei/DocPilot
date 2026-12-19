"""旧工作区迁移命令行组合根。"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from uuid import UUID

from app.config import settings
from app.infrastructure.database.session import create_database_engine, create_session_factory
from app.infrastructure.storage.filesystem import FilesystemObjectStorage
from app.infrastructure.storage.s3 import S3ObjectStorage
from app.migrations.legacy_workspace.importer import LegacyWorkspaceImporter
from app.migrations.legacy_workspace.report import write_report
from app.migrations.legacy_workspace.scanner import scan_workspace
from app.migrations.legacy_workspace.schemas import ImportRequest


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读扫描并迁移旧工作区")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--organization-id", type=UUID)
    parser.add_argument("--actor-user-id", type=UUID)
    parser.add_argument("workspace", type=Path)
    return parser.parse_args()


async def _real_import(arguments: argparse.Namespace):
    if arguments.organization_id is None or arguments.actor_user_id is None:
        raise SystemExit("正式导入必须提供 --organization-id 与 --actor-user-id")
    engine = create_database_engine(settings)
    if settings.storage_backend == "filesystem":
        storage = FilesystemObjectStorage(Path(settings.storage_bucket))
    else:
        import boto3
        from typing import cast
        from botocore.client import BaseClient

        storage = S3ObjectStorage(cast(BaseClient, boto3.client(
            "s3", endpoint_url=settings.storage_endpoint_url,
            aws_access_key_id=settings.minio_root_user,
            aws_secret_access_key=settings.minio_root_password,
            region_name="us-east-1",
        )), settings.storage_bucket)
    try:
        importer = LegacyWorkspaceImporter(create_session_factory(engine), storage)
        return await importer.import_workspace(ImportRequest(
            workspace=arguments.workspace,
            organization_id=arguments.organization_id,
            actor_user_id=arguments.actor_user_id,
        ))
    finally:
        await storage.close()
        await engine.dispose()


def main() -> None:
    arguments = _arguments()
    report = (
        scan_workspace(arguments.workspace).to_report(dry_run=True)
        if arguments.dry_run else asyncio.run(_real_import(arguments))
    )
    root = Path(__file__).resolve().parents[4]
    write_report(report, root / "logs")
    print(report.model_dump_json())


if __name__ == "__main__":
    main()
