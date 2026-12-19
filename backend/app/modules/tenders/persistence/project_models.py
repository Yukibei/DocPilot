"""招标处理项目 ORM 模型。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, CreatedAtMixin, UpdatedAtMixin, UUIDPrimaryKeyMixin
from app.modules.tenders.domain.status import TenderProjectStatus


class TenderProject(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "tender_projects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('uploaded','queued','extracting','analyzed','review_required',"
            "'generating','verifying','succeeded','failed','cancelled')",
            name="tender_projects_status",
        ),
        Index("ix_tender_projects_space_created", "organization_id", "space_id", "created_at"),
        Index(
            "uq_tender_projects_idempotency", "organization_id", "space_id",
            "created_by_user_id", "idempotency_key", unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    space_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("spaces.id", ondelete="CASCADE")
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    last_task_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(500))
    original_filename: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(255))
    source_storage_key: Mapped[str] = mapped_column(String(1024), unique=True)
    source_size_bytes: Mapped[int] = mapped_column(BigInteger)
    source_sha256: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[TenderProjectStatus] = mapped_column(
        String(30), default=TenderProjectStatus.UPLOADED, server_default="uploaded"
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    analysis_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    schema_version: Mapped[str | None] = mapped_column(String(30), nullable=True)
    analyzer_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    rule_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


__all__ = ["TenderProject"]
