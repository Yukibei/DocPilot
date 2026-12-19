"""招标处理产物 ORM 模型。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, CreatedAtMixin, UpdatedAtMixin, UUIDPrimaryKeyMixin
from app.modules.tenders.domain.status import ArtifactQaStatus, TenderArtifactType


class TenderArtifact(UUIDPrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, Base):
    __tablename__ = "tender_artifacts"
    __table_args__ = (
        CheckConstraint(
            "artifact_type IN ('must_clauses_docx','chapter_three_docx','bid_draft_docx',"
            "'rendered_pdf','qa_report')",
            name="tender_artifacts_type",
        ),
        CheckConstraint(
            "qa_status IN ('pending','passed','failed')",
            name="tender_artifacts_qa_status",
        ),
        Index(
            "uq_tender_artifacts_version", "project_id", "artifact_type", "version_number",
            unique=True,
        ),
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("tender_projects.id", ondelete="CASCADE")
    )
    artifact_type: Mapped[TenderArtifactType] = mapped_column(String(40))
    version_number: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(1024), unique=True)
    filename: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    qa_status: Mapped[ArtifactQaStatus] = mapped_column(
        String(20), default=ArtifactQaStatus.PENDING, server_default="pending"
    )
    qa_report_storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)


__all__ = ["TenderArtifact"]
