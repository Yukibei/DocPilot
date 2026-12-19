"""持久任务与 Outbox 的固定状态契约。"""
from enum import StrEnum


class TaskStatus(StrEnum):
    QUEUED = "queued"
    CLAIMED = "claimed"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskStage(StrEnum):
    QUEUED = "queued"
    CLAIMED = "claimed"
    RUNNING = "running"
    COMPLETED = "completed"
    RETRY = "retry"
    RECOVERED = "recovered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class OutboxStatus(StrEnum):
    PENDING = "pending"
    PUBLISHED = "published"
    FAILED = "failed"


class TaskErrorCode(StrEnum):
    EXECUTION_FAILED = "execution_failed"
    INVALID_PAYLOAD = "invalid_payload"
    STORAGE_DELETE_FAILED = "storage_delete_failed"
    DOCUMENT_NOT_FOUND = "document_not_found"


__all__ = ["OutboxStatus", "TaskErrorCode", "TaskStage", "TaskStatus"]
