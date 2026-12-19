"""存储配置；路径读取不产生文件系统副作用。"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings

from app.core.config.application import BACKEND_DIR, SETTINGS_CONFIG


class StorageSettings(BaseSettings):
    """旧工作区与后续对象存储的配置边界。"""

    model_config = SETTINGS_CONFIG

    workspace_dir: str = Field(
        default=str(BACKEND_DIR / "workspace"),
        min_length=1,
        max_length=4096,
    )
    session_ttl_hours: float = Field(0.0, ge=0, allow_inf_nan=False)
    storage_backend: Literal["filesystem", "s3"] = "filesystem"
    storage_bucket: str = Field("docpilot", min_length=1, max_length=255)
    storage_endpoint_url: str = Field("http://127.0.0.1:19000", min_length=1, max_length=2048)
    minio_root_user: str = Field("", max_length=512)
    minio_root_password: str = Field("", max_length=4096)
    document_max_bytes: int = Field(50 * 1024 * 1024, ge=1024, le=1024 * 1024 * 1024)
    tender_pdf_max_bytes: int = Field(200 * 1024 * 1024, ge=1024, le=2 * 1024 * 1024 * 1024)
    tender_pdf_max_pages: int = Field(2000, ge=1, le=20_000)

    @property
    def workspace(self) -> Path:
        return Path(self.workspace_dir)
