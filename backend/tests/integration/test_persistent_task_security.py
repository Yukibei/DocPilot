"""持久任务对象授权、心跳、清理键与错误脱敏测试。"""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from redis.asyncio import Redis

from app.core.config.database import DatabaseSettings
from app.infrastructure.database.session import create_database_engine, create_session_factory
from app.modules.tasks import worker as task_worker
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tasks.worker import process_task
from tests.integration.test_persistent_tasks import ORG, PASSWORD, USER, client

OTHER = UUID("00000000-0000-0000-0000-000000000903")
THIRD = UUID("00000000-0000-0000-0000-000000000904")
SPACE = UUID("00000000-0000-0000-0000-000000000905")
DOCUMENT = UUID("00000000-0000-0000-0000-000000000906")

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)


async def _prepare_resources() -> None:
    engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
    try:
        async with engine.begin() as connection:
            for user_id, email, display_name in (
                (OTHER, "tasks-manager@example.test", "任务经理"),
                (THIRD, "tasks-third@example.test", "任务旁观者"),
            ):
                await connection.execute(text(
                    "INSERT INTO users(id,organization_id,email,display_name,status,password_hash) "
                    "SELECT :id,:org,:email,:display_name,'active',password_hash "
                    "FROM users WHERE id=:source_user"
                ), {
                    "id": user_id, "org": ORG, "email": email,
                    "display_name": display_name, "source_user": USER,
                })
            parameters = {
                "space": SPACE, "org": ORG, "user": USER,
                "other": OTHER, "document": DOCUMENT,
            }
            await connection.execute(text(
                "INSERT INTO spaces(id,organization_id,name,kind) "
                "VALUES (:space,:org,'任务空间','project')"
            ), parameters)
            await connection.execute(text(
                "INSERT INTO space_memberships(space_id,user_id,access_level) VALUES "
                "(:space,:user,'viewer'),(:space,:other,'manager')"
            ), parameters)
            await connection.execute(text(
                "INSERT INTO documents(id,space_id,organization_id,created_by_user_id,title,status) "
                "VALUES (:document,:space,:org,:user,'任务文档','active')"
            ), parameters)
    finally:
        await engine.dispose()


def _login(client: TestClient, email: str) -> None:
    client.cookies.clear()
    response = client.post(
        "/api/v2/auth/login", json={"username": email, "password": PASSWORD}
    )
    assert response.status_code == 200


def test_create_validates_space_document_and_document_view(client: TestClient) -> None:
    asyncio.run(_prepare_resources())
    health = client.post(
        "/api/v2/tasks",
        json={"space_id": str(SPACE), "payload": {"kind": "health_probe"}},
    )
    document = client.post(
        "/api/v2/tasks",
        json={
            "space_id": str(SPACE),
            "payload": {"kind": "document_metadata_probe", "document_id": str(DOCUMENT)},
        },
    )

    assert health.status_code == 201
    assert document.status_code == 403


def test_task_idor_allows_space_manager_but_hides_from_other_user(client: TestClient) -> None:
    asyncio.run(_prepare_resources())
    task_id = client.post(
        "/api/v2/tasks",
        json={"space_id": str(SPACE), "payload": {"kind": "health_probe"}},
    ).json()["id"]

    _login(client, "tasks-manager@example.test")
    assert client.get(f"/api/v2/tasks/{task_id}").status_code == 200
    _login(client, "tasks-third@example.test")
    assert client.get(f"/api/v2/tasks/{task_id}").status_code == 404
    assert client.post(f"/api/v2/tasks/{task_id}/cancel").status_code == 404


def test_storage_cleanup_rejects_cross_tenant_key_without_delete(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted = False

    class FakeS3:
        def delete_object(self, **_kwargs: str) -> None:
            nonlocal deleted
            deleted = True

        def close(self) -> None:
            return None

    monkeypatch.setattr(task_worker.boto3, "client", lambda *_args, **_kwargs: FakeS3())

    async def exercise() -> dict[str, str | None]:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        factory = create_session_factory(engine)
        try:
            async with engine.begin() as connection:
                task_id = await connection.scalar(text(
                    "INSERT INTO tasks(organization_id,actor_user_id,task_type,payload,max_retries) "
                    "VALUES (:org,:user,'storage.cleanup',CAST(:payload AS jsonb),0) RETURNING id"
                ), {
                    "org": ORG, "user": USER,
                    "payload": '{"kind":"storage.cleanup","organization_id":"00000000-0000-0000-0000-000000009999","actor_user_id":"00000000-0000-0000-0000-000000000902","object_key":"org/00000000-0000-0000-0000-000000009999/private.docx","reason":"test"}',
                })
            assert task_id is not None
            await process_task(task_id, factory)
            async with factory() as session:
                row = (await session.execute(text(
                    "SELECT error_code,error_message FROM tasks WHERE id=:id"
                ), {"id": task_id})).one()
                return {"code": row[0], "message": row[1]}
        finally:
            await engine.dispose()

    state = asyncio.run(exercise())
    assert deleted is False
    assert state == {"code": "invalid_payload", "message": "任务载荷无效"}


def test_active_long_task_heartbeat_prevents_stale_recovery(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    task_id = UUID(client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}}
    ).json()["id"])

    async def slow(payload):
        await asyncio.sleep(0.4)
        return await task_worker.execute_payload.__wrapped__(payload)

    original = task_worker.execute_payload
    async def delayed(payload):
        await asyncio.sleep(0.4)
        return await original(payload)
    monkeypatch.setattr(task_worker, "execute_payload", delayed)

    async def recover() -> int:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        try:
            await asyncio.sleep(0.2)
            async with create_session_factory(engine)() as session:
                count = await TaskRepository(session).recover_stale(stale_seconds=0.1)
                await session.commit()
                return count
        finally:
            await engine.dispose()

    engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
    factory = create_session_factory(engine)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            running = pool.submit(asyncio.run, process_task(task_id, factory, 0.03))
            recovered = pool.submit(asyncio.run, recover())
            assert recovered.result(timeout=5) == 0
            assert running.result(timeout=5) is True
    finally:
        asyncio.run(engine.dispose())


def test_worker_process_restart_recovers_running_task(client: TestClient) -> None:
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
    environment = os.environ.copy()
    environment["WORKER_TEST_HEALTH_DELAY_SECONDS"] = "5"
    environment["WORKER_STALE_SECONDS"] = "1"
    queue_key = "docpilot:test:task9-process-restart"
    environment["TASK_QUEUE_KEY"] = queue_key
    task_id = client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}, "max_retries": 0}
    ).json()["id"]

    def script(name: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "bash", "-c",
                "export RUN_INFRA_INTEGRATION=1 "
                "WORKER_TEST_HEALTH_DELAY_SECONDS=5 WORKER_STALE_SECONDS=1 "
                f"TASK_QUEUE_KEY={queue_key}; "
                f"bash scripts/backend/worker/{name}.sh",
            ], cwd=root,
            env=environment, capture_output=True, text=True, encoding="utf-8",
            errors="replace", check=False, timeout=15,
        )

    def status() -> str:
        response = client.get(f"/api/v2/tasks/{task_id}")
        assert response.status_code == 200
        return response.json()["status"]

    try:
        script("stop")
        assert script("start").returncode == 0
        deadline = time.monotonic() + 12
        while status() != "running" and time.monotonic() < deadline:
            time.sleep(0.1)
        assert status() == "running"
        stopped = script("stop")
        assert stopped.returncode in {0, 1}
        if stopped.returncode == 1:
            assert "进程不存在" in stopped.stdout + stopped.stderr
        time.sleep(1.2)
        assert script("start").returncode == 0
        deadline = time.monotonic() + 15
        while status() != "succeeded" and time.monotonic() < deadline:
            time.sleep(0.1)
        assert status() == "succeeded"
    finally:
        script("stop")
        async def cleanup_queue() -> None:
            redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
            try:
                await redis.delete(queue_key)
            finally:
                await redis.aclose()
        asyncio.run(cleanup_queue())


def test_execution_generation_fences_stale_worker_updates(client: TestClient) -> None:
    task_id = UUID(client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}}
    ).json()["id"])

    async def exercise() -> tuple[bool, bool, bool, str, str]:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        factory = create_session_factory(engine)
        try:
            async with factory() as session:
                repository = TaskRepository(session)
                first = await repository.claim(task_id)
                assert first is not None and first.generation == 1
                assert await repository.mark_running(first)
                await session.commit()
            async with engine.begin() as connection:
                await connection.execute(text(
                    "UPDATE tasks SET heartbeat_at=now()-interval '1 hour' WHERE id=:id"
                ), {"id": task_id})
            async with factory() as session:
                await TaskRepository(session).recover_stale(stale_seconds=1)
                await session.commit()
            async with factory() as session:
                repository = TaskRepository(session)
                second = await repository.claim(task_id)
                assert second is not None and second.generation == 2
                assert await repository.mark_running(second)
                assert await repository.succeeded(
                    second, {"kind": "health_probe", "ok": True, "detail": "worker-b"}
                )
                await session.commit()
            async with factory() as session:
                repository = TaskRepository(session)
                old_heartbeat = await repository.heartbeat(task_id, first.generation)
                old_success = await repository.succeeded(
                    first, {"kind": "health_probe", "ok": True, "detail": "worker-a"}
                )
                old_failure = await repository.failed(
                    first, "stale failure", task_worker.TaskErrorCode.EXECUTION_FAILED
                )
                await session.commit()
            state = client.get(f"/api/v2/tasks/{task_id}").json()
            return (
                old_heartbeat, old_success, old_failure,
                state["status"], state["result"]["detail"],
            )
        finally:
            await engine.dispose()

    assert asyncio.run(exercise()) == (False, False, False, "succeeded", "worker-b")
