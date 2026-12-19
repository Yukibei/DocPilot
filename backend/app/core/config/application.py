"""应用与外部能力配置。"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[3]
SETTINGS_CONFIG = SettingsConfigDict(
    env_file=BACKEND_DIR / ".env",
    env_file_encoding="utf-8",
    extra="ignore",
)

_SOFFICE_CANDIDATES = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice",
    "/usr/local/bin/soffice",
    "/opt/libreoffice/program/soffice",
)


def _detect_soffice() -> str:
    found = shutil.which("soffice")
    if found:
        return found
    return next((path for path in _SOFFICE_CANDIDATES if Path(path).exists()), "")


class ApplicationSettings(BaseSettings):
    """HTTP 应用、LLM 与文档转换配置。"""

    model_config = SETTINGS_CONFIG

    app_title: str = Field("DocPilot 企业版", min_length=1, max_length=200)
    app_version: str = Field("0.1.0", min_length=1, max_length=50)
    app_description: str = Field(
        "上传 Word 文档，通过对话完成跨文档复制、润色、文表互转等修改，"
        "预览满意后下载。",
        min_length=1,
        max_length=1000,
    )
    allowed_origins: tuple[str, ...] = Field(
        default=("http://localhost:5173", "http://127.0.0.1:5173"),
        min_length=1,
    )
    allow_credentials: bool = False
    port: int = Field(8000, ge=1, le=65535)

    openai_base_url: str = Field(
        "https://api.openai.com/v1", min_length=1, max_length=2048
    )
    openai_api_key: str = Field("", max_length=8192)
    openai_model: str = Field("gpt-4o", min_length=1, max_length=200)
    openai_plan_model: str = Field("", max_length=200)
    openai_polish_model: str = Field("", max_length=200)
    openai_fast_model: str = Field("", max_length=200)

    soffice_path: str = Field("", max_length=4096)
    cad_oda_converter: str = Field("", max_length=4096)
    cad_conversion_timeout_seconds: int = Field(600, ge=1, le=3600)
    llm_timeout: float = Field(120.0, gt=0, allow_inf_nan=False)
    llm_max_retries: int = Field(2, ge=0)
    llm_retry_backoff_seconds: float = Field(0.5, ge=0, allow_inf_nan=False)
    llm_circuit_failure_threshold: int = Field(5, ge=1)
    llm_circuit_cooldown_seconds: float = Field(
        60.0,
        gt=0,
        allow_inf_nan=False,
    )
    plan_max_retries: int = Field(3, ge=0)
    tool_loop_max_steps: int = Field(8, ge=1)

    @model_validator(mode="after")
    def validate_cors_credentials(self) -> Self:
        if self.allow_credentials and "*" in self.allowed_origins:
            raise ValueError("启用 CORS credentials 时不允许使用通配符来源")
        return self

    @property
    def soffice(self) -> str:
        return self.soffice_path or _detect_soffice()

    @property
    def plan_model(self) -> str:
        return self.openai_plan_model or self.openai_model

    @property
    def polish_model(self) -> str:
        return self.openai_polish_model or self.openai_model

    @property
    def fast_model(self) -> str:
        return self.openai_fast_model
