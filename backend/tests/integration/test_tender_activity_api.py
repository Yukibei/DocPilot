"""招标项目恢复、活动流和对话的真实 PostgreSQL 集成测试。"""
from __future__ import annotations

import asyncio
import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from tests.integration.infrastructure.spaces_support import (
    FOREIGN_SPACE,
    FOREIGN_USER,
    MEMBER,
    ORG_A,
    ORG_B,
    PROJECT,
    client,
    execute_sql,
    login,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="需要通过 scripts/backend/check.sh --integration 运行",
)

PROJECT_ONE = UUID("00000000-0000-0000-0000-000000001301")
PROJECT_TWO = UUID("00000000-0000-0000-0000-000000001302")
FOREIGN_PROJECT = UUID("00000000-0000-0000-0000-000000001303")


async def _prepare() -> None:
    await execute_sql(
        (
            "WITH role AS (INSERT INTO roles(organization_id,name,code) "
            "VALUES (:org_a,'招标处理员','tender-processor') RETURNING id), "
            "permission AS (INSERT INTO permissions(code,description) VALUES "
            "('document.view','查看文档'),('document.ai_edit','AI 编辑'),"
            "('document.edit','编辑文档') ON CONFLICT(code) DO UPDATE "
            "SET description=EXCLUDED.description RETURNING id), "
            "granting AS (INSERT INTO role_permissions(role_id,permission_id) "
            "SELECT role.id,permission.id FROM role,permission) "
            "INSERT INTO user_role_bindings(user_id,role_id) "
            "SELECT :member,role.id FROM role",
            "INSERT INTO tender_projects("
            "id,organization_id,space_id,created_by_user_id,title,original_filename,"
            "content_type,source_storage_key,source_size_bytes,source_sha256,status,progress"
            ") VALUES "
            "(:one,:org_a,:space,:member,'一号招标项目','一号.pdf','application/pdf',"
            "'tests/tender/one.pdf',120,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',"
            "'extracting',40),"
            "(:two,:org_a,:space,:member,'二号招标项目','二号.pdf','application/pdf',"
            "'tests/tender/two.pdf',220,'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',"
            "'uploaded',0),"
            "(:foreign,:org_b,:foreign_space,:foreign_user,'外部招标项目','外部.pdf',"
            "'application/pdf','tests/tender/foreign.pdf',320,"
            "'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc','uploaded',0)",
            "INSERT INTO tender_task_events("
            "project_id,event_type,stage,progress,title,detail,page_number,item_count"
            ") VALUES "
            "(:one,'status','preparing_source',5,'开始分析','读取对象存储',NULL,NULL),"
            "(:foreign,'progress','extracting_pages',30,'外部事件',NULL,10,10),"
            "(:one,'progress','extracting_pages',40,'已读取第 20/50 页',NULL,20,20)",
            "INSERT INTO tender_messages(project_id,created_by_user_id,role,status,content) "
            "VALUES (:one,:member,'user','completed','请重点核对废标条款'),"
            "(:foreign,:foreign_user,'user','completed','外部消息')",
        ),
        {
            "org_a": ORG_A,
            "org_b": ORG_B,
            "member": MEMBER,
            "space": PROJECT,
            "foreign_space": FOREIGN_SPACE,
            "foreign_user": FOREIGN_USER,
            "one": PROJECT_ONE,
            "two": PROJECT_TWO,
            "foreign": FOREIGN_PROJECT,
        },
    )


def _ready(client: TestClient) -> None:
    asyncio.run(_prepare())
    login(client, "spaces-member@example.test")


def test_project_list_supports_refresh_recovery_and_tenant_isolation(
    client: TestClient,
) -> None:
    _ready(client)

    response = client.get(
        f"/api/v2/spaces/{PROJECT}/tenders", params={"page_size": 1}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["page"] == body["page_size"] == 1
    assert body["items"][0]["id"] in {str(PROJECT_ONE), str(PROJECT_TWO)}
    assert str(FOREIGN_PROJECT) not in {item["id"] for item in body["items"]}
    hidden = client.get(f"/api/v2/spaces/{PROJECT}/tenders/{FOREIGN_PROJECT}")
    assert hidden.status_code == 404


def test_event_cursor_and_messages_are_persistent_and_project_scoped(
    client: TestClient,
) -> None:
    _ready(client)
    base = f"/api/v2/spaces/{PROJECT}/tenders/{PROJECT_ONE}"

    events = client.get(f"{base}/events").json()
    assert [item["title"] for item in events["items"]] == [
        "开始分析",
        "已读取第 20/50 页",
    ]
    cursor = events["items"][0]["sequence"]
    incremental = client.get(
        f"{base}/events", params={"after_sequence": cursor}
    ).json()
    assert [item["page_number"] for item in incremental["items"]] == [20]
    assert incremental["next_sequence"] > cursor

    messages = client.get(f"{base}/messages").json()
    assert [item["content"] for item in messages] == ["请重点核对废标条款"]
    created = client.post(
        f"{base}/messages", json={"content": "  完成后生成三份 Word  "}
    )
    assert created.status_code == 201, created.text
    assert created.json()["content"] == "完成后生成三份 Word"
    assert len(client.get(f"{base}/messages").json()) == 2


def test_cross_space_activity_endpoints_return_not_found(client: TestClient) -> None:
    _ready(client)
    base = f"/api/v2/spaces/{PROJECT}/tenders/{FOREIGN_PROJECT}"

    assert client.get(f"{base}/events").status_code == 404
    assert client.get(f"{base}/messages").status_code == 404
    assert client.post(f"{base}/messages", json={"content": "越权"}).status_code == 404
