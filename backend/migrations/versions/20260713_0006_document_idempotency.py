"""增加文档上传幂等作用域。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260713_0006"
down_revision: str | None = "20260713_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("documents", sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("documents", sa.Column("idempotency_key", sa.String(128), nullable=True))
    op.create_foreign_key("fk_documents_organization_id_organizations", "documents", "organizations", ["organization_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_documents_created_by_user_id_users", "documents", "users", ["created_by_user_id"], ["id"], ondelete="SET NULL")
    op.create_unique_constraint("uq_documents_upload_idempotency", "documents", ["organization_id", "space_id", "created_by_user_id", "idempotency_key"])


def downgrade() -> None:
    op.drop_constraint("uq_documents_upload_idempotency", "documents", type_="unique")
    op.drop_constraint("fk_documents_created_by_user_id_users", "documents", type_="foreignkey")
    op.drop_constraint("fk_documents_organization_id_organizations", "documents", type_="foreignkey")
    for column in ("idempotency_key", "created_by_user_id", "organization_id"):
        op.drop_column("documents", column)
