"""同步固定权限目录并为系统管理员补齐授权。"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "20260715_0012"
down_revision: str | None = "20260713_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSION_CODES = (
    "document.view",
    "document.download",
    "document.edit",
    "document.ai_edit",
    "document.share",
    "approval.submit",
    "approval.review",
    "space.manage",
)


def upgrade() -> None:
    codes = ",".join(f"'{code}'" for code in PERMISSION_CODES)
    op.execute(
        "INSERT INTO permissions (code, description) "
        f"SELECT code, '' FROM unnest(ARRAY[{codes}]::text[]) AS code "
        "ON CONFLICT (code) DO NOTHING"
    )
    op.execute(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT roles.id, permissions.id FROM roles CROSS JOIN permissions "
        "WHERE roles.code = 'system-admin' "
        f"AND permissions.code IN ({codes}) "
        "ON CONFLICT (role_id, permission_id) DO NOTHING"
    )


def downgrade() -> None:
    # 权限目录属于持久业务数据；降级结构版本时保留，避免破坏已有角色绑定。
    pass
