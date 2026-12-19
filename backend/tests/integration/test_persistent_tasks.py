"""持久任务 API、Outbox 与 Redis Worker 的真实集成测试。"""
from __future__ import annotations
import asyncio
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.main import create_app
from app.core.config.database import DatabaseSettings
from app.infrastructure.database.session import create_database_engine, create_session_factory
from app.infrastructure.queue.redis_queue import RedisTaskQueue
from app.modules.tasks.service import dispatch_outbox
from app.modules.tasks import worker as task_worker
from app.modules.tasks.payloads import HealthProbeResult
from app.modules.tasks.repositories.state import TaskRepository
from app.modules.tasks.worker import process_task
pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)
ORG = UUID("00000000-0000-0000-0000-000000000901")
USER = UUID("00000000-0000-0000-0000-000000000902")
EMAIL = "tasks@example.test"
PASSWORD = "Task9-Integration-Only!"
async def _setup() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
            await connection.execute(
                text("INSERT INTO organizations(id,name,slug) VALUES (:id,'任务测试组织','task9-tasks')"),
                {"id": ORG},
            )
            await connection.execute(
                text(
                    "INSERT INTO users(id,organization_id,email,display_name,status,password_hash) "
                    "VALUES (:id,:org,:email,'任务测试用户','active',:hash)"
                ),
                {
                    "id": USER, "org": ORG, "email": EMAIL,
                    "hash": PasswordHasher().hash(PASSWORD),
                },
            )
    finally:
        await engine.dispose()
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    try:
        await redis.delete("docpilot:tasks")
    finally:
        await redis.aclose()
async def _cleanup() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": ORG})
    finally:
        await engine.dispose()
@pytest.fixture
def client() -> Iterator[TestClient]:
    asyncio.run(_setup())
    try:
        with TestClient(create_app()) as active:
            login = active.post("/api/v2/auth/login", json={"username": EMAIL, "password": PASSWORD})
            assert login.status_code == 200
            yield active
    finally:
        asyncio.run(_cleanup())
def test_submit_creates_queued_task_and_pending_outbox_atomically(client: TestClient) -> None:
    response = client.post(
        "/api/v2/tasks",
        json={"payload": {"kind": "health_probe"}, "max_retries": 2},
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "queued"
    async def counts() -> tuple[int, int]:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.connect() as connection:
                tasks = await connection.scalar(text("SELECT count(*) FROM tasks WHERE id=:id"), {"id": UUID(response.json()["id"])})
                outbox = await connection.scalar(text("SELECT count(*) FROM task_outbox WHERE task_id=:id AND status='pending'"), {"id": UUID(response.json()["id"])})
                return int(tasks or 0), int(outbox or 0)
        finally:
            await engine.dispose()
    assert asyncio.run(counts()) == (1, 1)
def test_get_and_cancel_queued_task(client: TestClient) -> None:
    created = client.post(
        "/api/v2/tasks",
        json={"payload": {"kind": "health_probe"}, "max_retries": 1},
    )
    task_id = created.json()["id"]
    status_response = client.get(f"/api/v2/tasks/{task_id}")
    cancel = client.post(f"/api/v2/tasks/{task_id}/cancel")
    after = client.get(f"/api/v2/tasks/{task_id}")
    assert status_response.status_code == 200
    assert cancel.status_code == 204
    assert after.json()["status"] == "cancelled"
def test_cross_organization_task_is_hidden(client: TestClient) -> None:
    assert client.get(
        "/api/v2/tasks/00000000-0000-0000-0000-000000009999"
    ).status_code == 404
def test_dispatch_and_duplicate_delivery_execute_only_once(client: TestClient) -> None:
    created = client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}, "max_retries": 1}
    )
    task_id = UUID(created.json()["id"])
    async def dispatch_and_process() -> tuple[int, bool, bool]:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        factory = create_session_factory(engine)
        queue = RedisTaskQueue.from_url(os.environ["REDIS_URL"])
        try:
            async with factory() as session:
                published = await dispatch_outbox(session, queue)
            received = await queue.receive(timeout_seconds=1)
            assert received == task_id
            first = await process_task(task_id, factory)
            await queue.publish(task_id)
            duplicate = await queue.receive(timeout_seconds=1)
            assert duplicate == task_id
            second = await process_task(task_id, factory)
            return published, first, second
        finally:
            await queue.close()
            await engine.dispose()
    assert asyncio.run(dispatch_and_process()) == (1, True, False)
    state = client.get(f"/api/v2/tasks/{task_id}").json()
    assert state["status"] == "succeeded"
    assert state["progress"] == 100
def test_stale_claimed_task_is_recovered_to_queue(client: TestClient) -> None:
    created = client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}, "max_retries": 2}
    )
    task_id = UUID(created.json()["id"])
    async def recover() -> int:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("UPDATE tasks SET status='claimed', heartbeat_at=now()-interval '1 hour' WHERE id=:id"),
                    {"id": task_id},
                )
            from app.modules.tasks.repositories.state import TaskRepository
            from sqlalchemy.ext.asyncio import async_sessionmaker
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                count = await TaskRepository(session).recover_stale(stale_seconds=60)
                await session.commit()
                return count
        finally:
            await engine.dispose()
    assert asyncio.run(recover()) == 1
    assert client.get(f"/api/v2/tasks/{task_id}").json()["status"] == "queued"
def test_database_default_status_is_queued(client: TestClient) -> None:
    async def insert_raw() -> str:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                return str(await connection.scalar(text(
                    "INSERT INTO tasks(organization_id,actor_user_id,task_type,payload) "
                    "VALUES (:org,:user,'health_probe','{\"kind\":\"health_probe\"}') RETURNING status"
                ), {"org": ORG, "user": USER}))
        finally:
            await engine.dispose()
    assert asyncio.run(insert_raw()) == "queued"
def test_outbox_publish_failure_stays_pending_then_republishes(client: TestClient) -> None:
    created = client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}}
    )
    task_id = UUID(created.json()["id"])
    class PublishThenFailQueue:
        def __init__(self, queue: RedisTaskQueue) -> None:
            self._queue = queue
        async def publish(self, queued_task_id: UUID) -> None:
            await self._queue.publish(queued_task_id)
            raise RuntimeError("模拟发布后数据库提交前失败")
        async def receive(self, timeout_seconds: int = 5) -> UUID | None:
            return await self._queue.receive(timeout_seconds)
        async def close(self) -> None:
            await self._queue.close()
    async def exercise() -> tuple[str, int, bool, bool]:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        factory = create_session_factory(engine)
        queue = RedisTaskQueue.from_url(os.environ["REDIS_URL"])
        try:
            async with factory() as session:
                with pytest.raises(RuntimeError):
                    await dispatch_outbox(session, PublishThenFailQueue(queue))
                await session.rollback()
            async with factory() as session:
                status_value = await session.scalar(
                    text("SELECT status FROM task_outbox WHERE task_id=:id"), {"id": task_id}
                )
                published = await dispatch_outbox(session, queue)
            first_id = await queue.receive(1)
            second_id = await queue.receive(1)
            assert first_id == second_id == task_id
            return str(status_value), published, await process_task(task_id, factory), await process_task(task_id, factory)
        finally:
            await queue.close()
            await engine.dispose()
    assert asyncio.run(exercise()) == ("pending", 1, True, False)
def test_claimed_task_can_be_cancelled_without_worker_overwrite(client: TestClient) -> None:
    task_id = UUID(client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}}
    ).json()["id"])
    async def claim() -> None:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        factory = create_session_factory(engine)
        try:
            async with factory() as session:
                assert await TaskRepository(session).claim(task_id) is not None
                await session.commit()
        finally:
            await engine.dispose()
    asyncio.run(claim())
    assert client.post(f"/api/v2/tasks/{task_id}/cancel").status_code == 204
    engine_settings = DatabaseSettings(database_url=os.environ["DATABASE_URL"])
    async def cannot_process() -> bool:
        engine = create_database_engine(engine_settings)
        try:
            return await process_task(task_id, create_session_factory(engine))
        finally:
            await engine.dispose()
    assert asyncio.run(cannot_process()) is False
    assert client.get(f"/api/v2/tasks/{task_id}").json()["status"] == "cancelled"
def test_restart_recovers_orphan_stale_and_retry_tasks(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = [UUID(client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}, "max_retries": 1}
    ).json()["id"]) for _ in range(2)]
    calls = 0
    async def flaky(_payload: object) -> HealthProbeResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("首次执行失败")
        return HealthProbeResult(detail="restart-ok")
    monkeypatch.setattr(task_worker, "execute_payload", flaky)
    async def exercise() -> tuple[int, list[str]]:
        engine = create_database_engine(DatabaseSettings(database_url=os.environ["DATABASE_URL"]))
        factory = create_session_factory(engine)
        queue = RedisTaskQueue.from_url(os.environ["REDIS_URL"])
        try:
            async with factory() as session:
                await dispatch_outbox(session, queue)
            assert await queue.receive(1) in ids
            assert await queue.receive(1) in ids
            async with engine.begin() as connection:
                await connection.execute(text(
                    "UPDATE tasks SET status='claimed',heartbeat_at=NULL,claimed_at=:old WHERE id=:id"
                ), {"old": datetime.now(UTC)-timedelta(hours=1), "id": ids[1]})
            async with factory() as session:
                recovered = await TaskRepository(session).recover_for_restart(stale_seconds=60)
                await session.commit()
            async with factory() as session:
                await dispatch_outbox(session, queue)
            received = [await queue.receive(1), await queue.receive(1)]
            for queued_id in received:
                if queued_id is not None:
                    await process_task(queued_id, factory)
            async with engine.begin() as connection:
                await connection.execute(text(
                    "UPDATE tasks SET available_at=now() WHERE status='queued'"
                ))
                await connection.execute(text(
                    "UPDATE task_outbox SET available_at=now() WHERE status='pending'"
                ))
            async with factory() as session:
                await dispatch_outbox(session, queue)
            retry_id = await queue.receive(2)
            if retry_id is not None:
                await process_task(retry_id, factory)
            states = [client.get(f"/api/v2/tasks/{item}").json()["status"] for item in ids]
            return recovered, states
        finally:
            await queue.close()
            await engine.dispose()
    recovered, states = asyncio.run(exercise())
    assert recovered >= 2
    assert states == ["succeeded", "succeeded"]
