"""持久任务结果、稳定错误码与公开载荷边界测试。"""
from __future__ import annotations

import asyncio
import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config.database import DatabaseSettings
from app.infrastructure.database.session import create_database_engine, create_session_factory
from app.modules.tasks import worker as task_worker
from app.modules.tasks.worker import process_task
from tests.integration.test_persistent_tasks import client

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)


def _process(task_id: UUID) -> bool:
    async def run() -> bool:
        engine = create_database_engine(
            DatabaseSettings(database_url=os.environ["DATABASE_URL"])
        )
        try:
            return await process_task(task_id, create_session_factory(engine))
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_success_response_exposes_discriminated_result(client: TestClient) -> None:
    created = client.post(
        "/api/v2/tasks", json={"payload": {"kind": "health_probe"}}
    )
    task_id = UUID(created.json()["id"])

    assert _process(task_id) is True
    response = client.get(f"/api/v2/tasks/{task_id}")

    assert response.status_code == 200
    assert response.json()["result"] == {
        "kind": "health_probe", "ok": True, "detail": "health-ok"
    }
    assert response.json()["error_code"] is None


def test_final_failure_exposes_stable_error_code(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(_payload: object) -> object:
        raise RuntimeError("稳定失败")

    monkeypatch.setattr(task_worker, "execute_payload", fail)
    created = client.post(
        "/api/v2/tasks",
        json={"payload": {"kind": "health_probe"}, "max_retries": 0},
    )
    task_id = UUID(created.json()["id"])

    assert _process(task_id) is True
    response = client.get(f"/api/v2/tasks/{task_id}")

    assert response.json()["status"] == "failed"
    assert response.json()["error_code"] == "execution_failed"
    assert "稳定失败" in response.json()["error_message"]


def test_public_api_rejects_internal_storage_cleanup_payload(client: TestClient) -> None:
    response = client.post(
        "/api/v2/tasks",
        json={
            "payload": {
                "kind": "storage.cleanup",
                "organization_id": "00000000-0000-0000-0000-000000000901",
                "actor_user_id": "00000000-0000-0000-0000-000000000902",
                "object_key": "private/object.docx",
                "reason": "external-forgery",
            }
        },
    )

    assert response.status_code == 422
