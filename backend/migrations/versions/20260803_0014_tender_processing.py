"""建立招标文件处理项目、分析结果与产物表。"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260803_0014"
down_revision: str | None = "20260715_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _uuid() -> sa.Column[object]:
    return sa.Column(
        "id", postgresql.UUID(as_uuid=True), primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def _timestamps(*, updated: bool) -> list[sa.Column[object]]:
    columns = [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    ]
    if updated:
        columns.append(sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ))
    return columns


def _updated_trigger(table: str) -> None:
    op.execute(
        f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )


def upgrade() -> None:
    op.create_table(
        "tender_projects",
        _uuid(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("space_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("last_task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("original_filename", sa.String(500), nullable=False),
        sa.Column("content_type", sa.String(255), nullable=False),
        sa.Column("source_storage_key", sa.String(1024), nullable=False, unique=True),
        sa.Column("source_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="uploaded"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("analysis_revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("snapshot_storage_key", sa.String(1024), nullable=True),
        sa.Column("schema_version", sa.String(30), nullable=True),
        sa.Column("analyzer_version", sa.String(50), nullable=True),
        sa.Column("rule_version", sa.String(50), nullable=True),
        sa.Column("model_version", sa.String(100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        *_timestamps(updated=True),
        sa.CheckConstraint(
            "status IN ('uploaded','queued','extracting','analyzed','review_required',"
            "'generating','verifying','succeeded','failed','cancelled')",
            name="ck_tender_projects_status",
        ),
    )
    op.create_index(
        "ix_tender_projects_space_created", "tender_projects",
        ["organization_id", "space_id", "created_at"],
    )
    op.create_index(
        "uq_tender_projects_idempotency", "tender_projects",
        ["organization_id", "space_id", "created_by_user_id", "idempotency_key"],
        unique=True, postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    _updated_trigger("tender_projects")

    op.create_table(
        "tender_chapters",
        _uuid(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tender_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chapter_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("start_page", sa.Integer(), nullable=False),
        sa.Column("end_page", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(updated=True),
    )
    op.create_index(
        "uq_tender_chapters_number", "tender_chapters",
        ["project_id", "chapter_number"], unique=True,
    )
    _updated_trigger("tender_chapters")

    op.create_table(
        "tender_clauses",
        _uuid(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tender_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("clause_id", sa.String(40), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("risk_level", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=False),
        sa.Column("end_offset", sa.Integer(), nullable=False),
        sa.Column("keyword", sa.String(30), nullable=False),
        sa.Column("evidence_context", sa.Text(), nullable=False),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(updated=True),
        sa.CheckConstraint("category IN ('qualification_hard','material_required','scoring_condition','performance_obligation','exception_or_terminology','other_mandatory')", name="ck_tender_clauses_category"),
        sa.CheckConstraint("risk_level IN ('critical','high','medium','low','info')", name="ck_tender_clauses_risk"),
        sa.CheckConstraint("review_status IN ('pending','confirmed','rejected','edited')", name="ck_tender_clauses_review_status"),
    )
    op.create_index("uq_tender_clauses_clause_id", "tender_clauses", ["project_id", "clause_id"], unique=True)
    op.create_index("ix_tender_clauses_review", "tender_clauses", ["project_id", "review_status", "risk_level"])
    _updated_trigger("tender_clauses")

    op.create_table(
        "tender_facts",
        _uuid(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tender_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fact_key", sa.String(100), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("source_text", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("confirmed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("placeholder", sa.String(300), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(updated=True),
    )
    op.create_index("uq_tender_facts_key", "tender_facts", ["project_id", "fact_key"], unique=True)
    _updated_trigger("tender_facts")

    op.create_table(
        "tender_review_events",
        _uuid(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tender_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(20), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        *_timestamps(updated=False),
        sa.CheckConstraint("entity_type IN ('chapter','clause','fact')", name="ck_tender_review_events_entity_type"),
    )
    op.create_index(
        "ix_tender_review_events_project", "tender_review_events",
        ["project_id", "created_at"],
    )

    op.create_table(
        "tender_artifacts",
        _uuid(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tender_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("artifact_type", sa.String(40), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(1024), nullable=False, unique=True),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("content_type", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("qa_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("qa_report_storage_key", sa.String(1024), nullable=True),
        *_timestamps(updated=True),
        sa.CheckConstraint("artifact_type IN ('must_clauses_docx','chapter_three_docx','bid_draft_docx','rendered_pdf','qa_report')", name="ck_tender_artifacts_type"),
        sa.CheckConstraint("qa_status IN ('pending','passed','failed')", name="ck_tender_artifacts_qa_status"),
    )
    op.create_index(
        "uq_tender_artifacts_version", "tender_artifacts",
        ["project_id", "artifact_type", "version_number"], unique=True,
    )
    _updated_trigger("tender_artifacts")


def downgrade() -> None:
    for table in (
        "tender_artifacts", "tender_facts", "tender_clauses",
        "tender_chapters", "tender_projects",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.drop_table("tender_artifacts")
    op.drop_table("tender_review_events")
    op.drop_table("tender_facts")
    op.drop_table("tender_clauses")
    op.drop_table("tender_chapters")
    op.drop_table("tender_projects")
