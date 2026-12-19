"""Redis 消费、Outbox 分发与持久任务 Worker。"""
from __future__ import annotations

import asyncio
import logging
import os
from uuid import UUID

import boto3
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.core.logging import configure_logging
from app.infrastructure.database.session import create_database_engine
from app.infrastructure.queue.redis_queue import RedisTaskQueue
from app.infrastructure.storage.factory import create_object_storage
from app.infrastructure.storage.port import ObjectStorage
from app.modules.tasks.payloads import (
    DocumentMetadataProbePayload, DocumentMetadataResult, HealthProbePayload,
    HealthProbeResult, StorageCleanupPayload, StorageCleanupResult,
    TenderAnalyzePayload, TASK_PAYLOAD_ADAPTER, TaskPayload, TaskResult,
    TenderGeneratePayload,
    serialize_result,
)
from app.modules.tasks.repositories.state import ClaimedTask, TaskRepository
from app.modules.tasks.states import TaskErrorCode
from app.modules.tasks.service import dispatch_outbox
from app.modules.tenders.worker import execute_tender_analysis
from app.modules.tenders.execution import execute_tender_generation
from app.modules.tenders.activity import TenderTaskReporter

_LOG = logging.getLogger(__name__)


async def execute_payload(payload: TaskPayload) -> TaskResult:
    if isinstance(payload, HealthProbePayload):
        delay = float(os.getenv("WORKER_TEST_HEALTH_DELAY_SECONDS", "0"))
        if delay > 0:
            await asyncio.sleep(delay)
        return HealthProbeResult(detail="health-ok")
    if isinstance(payload, DocumentMetadataProbePayload):
        return DocumentMetadataResult(
            document_id=payload.document_id, detail=f"document:{payload.document_id}"
        )
    if isinstance(payload, StorageCleanupPayload):
        client = boto3.client(
            "s3", endpoint_url=settings.storage_endpoint_url,
            aws_access_key_id=settings.minio_root_user,
            aws_secret_access_key=settings.minio_root_password,
            region_name="us-east-1",
        )
        try:
            await asyncio.to_thread(
                client.delete_object, Bucket=settings.storage_bucket, Key=payload.object_key
            )
        finally:
            client.close()
        return StorageCleanupResult(
            object_key=payload.object_key, detail="storage-cleaned"
        )
    raise ValueError("未知任务载荷")


def _validate_cleanup_payload(task_organization_id: UUID, payload: StorageCleanupPayload) -> None:
    expected_prefix = f"org/{task_organization_id}/"
    if payload.organization_id != task_organization_id or not payload.object_key.startswith(
        expected_prefix
    ):
        raise ValueError("任务载荷无效")


async def _heartbeat_task(
    task_id: UUID,
    generation: int,
    factory: async_sessionmaker[AsyncSession],
    interval_seconds: float,
) -> None:
    while True:
        await asyncio.sleep(interval_seconds)
        async with factory() as session:
            if not await TaskRepository(session).heartbeat(task_id, generation):
                return
            await session.commit()


async def process_task(
    task_id: UUID,
    factory: async_sessionmaker[AsyncSession],
    heartbeat_interval_seconds: float = 30.0,
    storage: ObjectStorage | None = None,
) -> bool:
    async with factory() as session:
        repository = TaskRepository(session)
        claimed = await repository.claim(task_id)
        if claimed is None:
            return False
        await session.commit()
    async with factory() as session:
        repository = TaskRepository(session)
        if not await repository.mark_running(claimed):
            return False
        await session.commit()
        payload: TaskPayload | None = None
        heartbeat = asyncio.create_task(
            _heartbeat_task(
                task_id, claimed.generation, factory, heartbeat_interval_seconds
            )
        )
        try:
            payload = TASK_PAYLOAD_ADAPTER.validate_python(claimed.payload)
            if isinstance(payload, StorageCleanupPayload):
                _validate_cleanup_payload(claimed.organization_id, payload)
            if isinstance(payload, (TenderAnalyzePayload, TenderGeneratePayload)):
                owned_storage = storage is None
                active_storage = storage or create_object_storage(settings)
                try:
                    if isinstance(payload, TenderAnalyzePayload):
                        result = await execute_tender_analysis(
                            payload,
                            claimed.organization_id,
                            session,
                            active_storage,
                            TenderTaskReporter(session, claimed, payload.project_id),
                        )
                    else:
                        result = await execute_tender_generation(
                            payload,
                            claimed.organization_id,
                            session,
                            active_storage,
                            TenderTaskReporter(session, claimed, payload.project_id),
                        )
                finally:
                    if owned_storage:
                        await active_storage.close()
            else:
                result = await execute_payload(payload)
            await repository.succeeded(claimed, serialize_result(result))
        except Exception as exc:
            _LOG.exception("任务执行失败：task_id=%s", task_id)
            if payload is None:
                code = TaskErrorCode.INVALID_PAYLOAD
            elif isinstance(payload, StorageCleanupPayload):
                code = (
                    TaskErrorCode.INVALID_PAYLOAD
                    if isinstance(exc, ValueError)
                    else TaskErrorCode.STORAGE_DELETE_FAILED
                )
            else:
                code = TaskErrorCode.EXECUTION_FAILED
            message = (
                "任务载荷无效"
                if code is TaskErrorCode.INVALID_PAYLOAD
                else str(exc).strip() or "任务执行失败"
            )
            await repository.failed(claimed, message, code)
        finally:
            heartbeat.cancel()
            try:
                await heartbeat
            except asyncio.CancelledError:
                pass
        await session.commit()
        return True


async def run_worker() -> None:
    engine = create_database_engine(settings)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    queue = RedisTaskQueue.from_url(settings.redis_url)
    storage = create_object_storage(settings)
    try:
        async with factory() as session:
            stale_seconds = int(os.getenv("WORKER_STALE_SECONDS", "300"))
            recovered = await TaskRepository(session).recover_for_restart(stale_seconds)
            await session.commit()
            _LOG.info("恢复陈旧任务：%d", recovered)
        while True:
            try:
                async with factory() as session:
                    await dispatch_outbox(session, queue)
            except Exception:
                _LOG.exception("Outbox 分发失败，稍后重试")
                await asyncio.sleep(1)
                continue
            try:
                task_id = await queue.receive()
            except Exception:
                # 长驻进程不能因队列的瞬时读取故障退出，否则任务会永远排队。
                _LOG.exception("任务队列读取失败，稍后重试")
                await asyncio.sleep(1)
                continue
            if task_id is not None:
                await process_task(task_id, factory, storage=storage)
    finally:
        await storage.close()
        await queue.close()
        await engine.dispose()


def main() -> None:
    configure_logging("worker")
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()


__all__ = ["execute_payload", "main", "process_task", "run_worker"]
