"""CAD 文档、分析版本与产物 ORM 模型。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, CreatedAtMixin, UpdatedAtMixin, UUIDPrimaryKeyMixin


class CadDocument(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "cad_documents"
    __table_args__ = (
        CheckConstraint("status IN ('processing','ready','failed')", name="cad_documents_status"),
        Index("ix_cad_documents_space_created", "organization_id", "space_id", "created_at"),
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
    original_filename: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(255))
    source_storage_key: Mapped[str] = mapped_column(String(1024), unique=True)
    source_size_bytes: Mapped[int] = mapped_column(BigInteger)
    source_sha256: Mapped[str] = mapped_column(String(64))
    source_version_number: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    current_analysis_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), default="processing", server_default="processing")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class CadAnalysisRun(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "cad_analysis_runs"
    __table_args__ = (
        CheckConstraint("status IN ('processing','ready','failed')", name="cad_analysis_runs_status"),
        Index("uq_cad_analysis_runs_version", "document_id", "version_number", unique=True),
    )

    document_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("cad_documents.id", ondelete="CASCADE")
    )
    version_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="processing", server_default="processing")
    schema_version: Mapped[str | None] = mapped_column(String(30), nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    report_storage_key: Mapped[str | None] = mapped_column(String(1024), unique=True, nullable=True)
    drawing_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    title_field_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    axis_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    axis_group_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    member_candidate_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    member_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    dimension_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    weld_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    material_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    review_required_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class CadArtifact(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "cad_artifacts"
    __table_args__ = (
        CheckConstraint(
            "artifact_type IN ('structured_report','member_inventory','member_annotations','axis_annotations')",
            name="cad_artifacts_type",
        ),
        Index("uq_cad_artifacts_run_type", "analysis_run_id", "artifact_type", unique=True),
    )

    analysis_run_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("cad_analysis_runs.id", ondelete="CASCADE")
    )
    artifact_type: Mapped[str] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(1024), unique=True)


__all__ = ["CadAnalysisRun", "CadArtifact", "CadDocument"]
