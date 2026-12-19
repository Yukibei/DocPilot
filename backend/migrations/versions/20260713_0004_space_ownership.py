"""增加空间所有者、部门归属与数据库一致性约束。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260713_0004"
down_revision: str | None = "20260713_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "spaces",
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column(
        "spaces",
        sa.Column(
            "department_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.drop_constraint("ck_spaces_kind", "spaces", type_="check")
    op.create_check_constraint(
        "ck_spaces_kind_binding",
        "spaces",
        "(kind='personal' AND owner_user_id IS NOT NULL AND department_id IS NULL) OR "
        "(kind='department' AND department_id IS NOT NULL AND owner_user_id IS NULL) OR "
        "(kind='project' AND owner_user_id IS NULL AND department_id IS NULL)",
    )
    op.create_index(
        "uq_spaces_personal_owner",
        "spaces",
        ["owner_user_id"],
        unique=True,
        postgresql_where=sa.text("kind='personal'"),
    )
    op.create_index(
        "uq_spaces_department_binding",
        "spaces",
        ["department_id"],
        unique=True,
        postgresql_where=sa.text("kind='department'"),
    )


def downgrade() -> None:
    op.drop_index("uq_spaces_department_binding", table_name="spaces")
    op.drop_index("uq_spaces_personal_owner", table_name="spaces")
    op.drop_constraint("ck_spaces_kind_binding", "spaces", type_="check")
    op.create_check_constraint(
        "ck_spaces_kind",
        "spaces",
        "kind IN ('personal','department','project')",
    )
    op.drop_column("spaces", "department_id")
    op.drop_column("spaces", "owner_user_id")
