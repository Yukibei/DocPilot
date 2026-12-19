"""增加空间类型、经理角色与当前空间偏好。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260713_0003"
down_revision: str | None = "20260712_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "spaces",
        sa.Column("kind", sa.String(20), nullable=False, server_default="project"),
    )
    op.create_check_constraint(
        "ck_spaces_kind",
        "spaces",
        "kind IN ('personal','department','project')",
    )
    op.drop_constraint("ck_space_memberships_access", "space_memberships", type_="check")
    op.execute("UPDATE space_memberships SET access_level='manager' WHERE access_level='admin'")
    op.create_check_constraint(
        "ck_space_memberships_access",
        "space_memberships",
        "access_level IN ('viewer','editor','manager')",
    )
    op.create_table(
        "user_preferences",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "current_space_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("spaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", name="uq_user_preferences_user_id"),
    )
    op.execute(
        "CREATE TRIGGER trg_user_preferences_updated_at "
        "BEFORE UPDATE ON user_preferences FOR EACH ROW "
        "EXECUTE FUNCTION set_updated_at()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_user_preferences_updated_at ON user_preferences")
    op.drop_table("user_preferences")
    op.drop_constraint("ck_space_memberships_access", "space_memberships", type_="check")
    op.execute("UPDATE space_memberships SET access_level='admin' WHERE access_level='manager'")
    op.create_check_constraint(
        "ck_space_memberships_access",
        "space_memberships",
        "access_level IN ('viewer','editor','admin')",
    )
    op.drop_constraint("ck_spaces_kind", "spaces", type_="check")
    op.drop_column("spaces", "kind")
