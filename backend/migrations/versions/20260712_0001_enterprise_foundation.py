"""建立企业组织、权限、文档与任务基础表。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260712_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column[object]:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def _created() -> sa.Column[object]:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def _updated() -> sa.Column[object]:
    return sa.Column(
        "updated_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def _uuid(name: str, target: str, *, nullable: bool = False, ondelete: str = "CASCADE") -> sa.Column[object]:
    return sa.Column(
        name,
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey(target, ondelete=ondelete),
        nullable=nullable,
    )


def _json(name: str, *, nullable: bool = False) -> sa.Column[object]:
    return sa.Column(
        name,
        postgresql.JSONB(astext_type=sa.Text()),
        nullable=nullable,
        server_default=None if nullable else sa.text("'{}'::jsonb"),
    )


def upgrade() -> None:
    op.create_table(
        "organizations", _id(), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False), _created(), _updated(),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.create_table(
        "departments", _id(), _uuid("organization_id", "organizations.id"),
        _uuid("parent_id", "departments.id", nullable=True, ondelete="SET NULL"),
        sa.Column("name", sa.String(200), nullable=False), _created(), _updated(),
        sa.UniqueConstraint("organization_id", "name", name="uq_departments_organization_name"),
    )
    op.create_index("ix_departments_parent_id", "departments", ["parent_id"])
    op.create_table(
        "users", _id(), _uuid("organization_id", "organizations.id"),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        _created(), _updated(),
        sa.UniqueConstraint("organization_id", "email", name="uq_users_organization_email"),
        sa.CheckConstraint("status IN ('active','disabled')", name="ck_users_status"),
    )
    op.create_table(
        "external_identities", _id(), _uuid("user_id", "users.id"),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False), _created(),
        sa.UniqueConstraint("provider", "subject", name="uq_external_identities_provider_subject"),
    )
    op.create_index("ix_external_identities_user_id", "external_identities", ["user_id"])
    op.create_table(
        "department_memberships", _id(), _uuid("department_id", "departments.id"),
        _uuid("user_id", "users.id"), _created(),
        sa.UniqueConstraint("department_id", "user_id", name="uq_department_memberships_pair"),
    )
    op.create_index("ix_department_memberships_user_id", "department_memberships", ["user_id"])
    op.create_table(
        "auth_sessions", _id(), _uuid("user_id", "users.id"),
        sa.Column("token_hash", sa.String(255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)), _created(), _updated(),
        sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token_hash"),
    )
    op.create_index("ix_auth_sessions_user_expires", "auth_sessions", ["user_id", "expires_at"])
    op.create_table(
        "roles", _id(), _uuid("organization_id", "organizations.id"),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code", sa.String(100), nullable=False), _created(), _updated(),
        sa.UniqueConstraint("organization_id", "code", name="uq_roles_organization_code"),
    )
    op.create_table(
        "permissions", _id(), sa.Column("code", sa.String(150), nullable=False),
        sa.Column("description", sa.String(500), nullable=False, server_default=""), _created(),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )
    op.create_table(
        "role_permissions", _id(), _uuid("role_id", "roles.id"),
        _uuid("permission_id", "permissions.id"), _created(),
        sa.UniqueConstraint("role_id", "permission_id", name="uq_role_permissions_pair"),
    )
    op.create_table(
        "user_role_bindings", _id(), _uuid("user_id", "users.id"),
        _uuid("role_id", "roles.id"), _created(),
        sa.UniqueConstraint("user_id", "role_id", name="uq_user_role_bindings_pair"),
    )
    op.create_table(
        "department_role_bindings", _id(), _uuid("department_id", "departments.id"),
        _uuid("role_id", "roles.id"), _created(),
        sa.UniqueConstraint("department_id", "role_id", name="uq_department_role_bindings_pair"),
    )
    op.create_table(
        "spaces", _id(), _uuid("organization_id", "organizations.id"),
        sa.Column("name", sa.String(200), nullable=False), _created(), _updated(),
        sa.UniqueConstraint("organization_id", "name", name="uq_spaces_organization_name"),
    )
    op.create_table(
        "space_memberships", _id(), _uuid("space_id", "spaces.id"),
        _uuid("user_id", "users.id"),
        sa.Column("access_level", sa.String(20), nullable=False, server_default="viewer"),
        _created(), _updated(),
        sa.UniqueConstraint("space_id", "user_id", name="uq_space_memberships_pair"),
        sa.CheckConstraint("access_level IN ('viewer','editor','admin')", name="ck_space_memberships_access"),
    )
    op.create_index("ix_space_memberships_user_id", "space_memberships", ["user_id"])
    op.create_table(
        "documents", _id(), _uuid("space_id", "spaces.id"),
        _uuid("owner_user_id", "users.id", nullable=True, ondelete="SET NULL"),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        _created(), _updated(),
        sa.CheckConstraint("status IN ('active','archived','deleted')", name="ck_documents_status"),
    )
    op.create_index("ix_documents_space_updated", "documents", ["space_id", "updated_at"])
    op.create_table(
        "document_versions", _id(), _uuid("document_id", "documents.id"),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(1024), nullable=False),
        _uuid("created_by_user_id", "users.id", nullable=True, ondelete="SET NULL"), _created(),
        sa.UniqueConstraint("document_id", "version_number", name="uq_document_versions_number"),
        sa.UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
        sa.CheckConstraint("version_number > 0", name="ck_document_versions_positive"),
    )
    op.create_index("ix_document_versions_document_id", "document_versions", ["document_id"])
    op.create_table(
        "tasks", _id(), _uuid("organization_id", "organizations.id"),
        _uuid("actor_user_id", "users.id", nullable=True, ondelete="SET NULL"),
        sa.Column("task_type", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        _json("payload"), _json("result", nullable=True), sa.Column("error_message", sa.Text()),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("finished_at", sa.DateTime(timezone=True)),
        _created(), _updated(),
        sa.CheckConstraint("status IN ('pending','running','succeeded','failed','cancelled')", name="ck_tasks_status"),
    )
    op.create_index("ix_tasks_dispatch", "tasks", ["status", "available_at"])
    op.create_table(
        "task_outbox", _id(), _uuid("task_id", "tasks.id"),
        sa.Column("event_type", sa.String(150), nullable=False), _json("payload"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("published_at", sa.DateTime(timezone=True)), _created(), _updated(),
        sa.CheckConstraint("status IN ('pending','published','failed')", name="ck_task_outbox_status"),
        sa.CheckConstraint("attempts >= 0", name="ck_task_outbox_attempts"),
    )
    op.create_index("ix_task_outbox_dispatch", "task_outbox", ["status", "available_at"])
    op.create_index("ix_task_outbox_task_id", "task_outbox", ["task_id"])
    op.execute(
        "CREATE FUNCTION set_updated_at() RETURNS trigger AS $$ "
        "BEGIN NEW.updated_at = clock_timestamp(); RETURN NEW; END; "
        "$$ LANGUAGE plpgsql"
    )
    for table in (
        "organizations", "departments", "users", "auth_sessions", "roles", "spaces",
        "space_memberships", "documents", "tasks", "task_outbox",
    ):
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )


def downgrade() -> None:
    for table in (
        "organizations", "departments", "users", "auth_sessions", "roles", "spaces",
        "space_memberships", "documents", "tasks", "task_outbox",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
    for table in (
        "task_outbox", "tasks", "document_versions", "documents", "space_memberships",
        "spaces", "department_role_bindings", "user_role_bindings", "role_permissions",
        "permissions", "roles", "auth_sessions", "department_memberships",
        "external_identities", "users", "departments", "organizations",
    ):
        op.drop_table(table)
