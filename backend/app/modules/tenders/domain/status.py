"""招标处理项目与产物状态。"""
from enum import StrEnum


class TenderProjectStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    EXTRACTING = "extracting"
    ANALYZED = "analyzed"
    REVIEW_REQUIRED = "review_required"
    GENERATING = "generating"
    VERIFYING = "verifying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TenderArtifactType(StrEnum):
    MUST_CLAUSES_DOCX = "must_clauses_docx"
    CHAPTER_THREE_DOCX = "chapter_three_docx"
    BID_DRAFT_DOCX = "bid_draft_docx"
    RENDERED_PDF = "rendered_pdf"
    QA_REPORT = "qa_report"


class ArtifactQaStatus(StrEnum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"


__all__ = ["ArtifactQaStatus", "TenderArtifactType", "TenderProjectStatus"]
