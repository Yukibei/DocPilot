"""安全配置。"""
from __future__ import annotations

from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings

from app.core.config.application import SETTINGS_CONFIG


class SecuritySettings(BaseSettings):
    """旧 API Key 与企业登录会话的强类型安全参数。"""

    model_config = SETTINGS_CONFIG

    docpilot_api_key: str = Field("", max_length=4096)
    app_env: Literal["development", "test", "production"] = "development"
    auth_password_enabled: bool = True
    auth_ldap_enabled: bool = False
    auth_ldap_url: str = Field("", max_length=2048)
    auth_oidc_enabled: bool = False
    auth_oidc_issuer: str = Field("", max_length=2048)
    auth_oidc_client_id: str = Field("", max_length=512)
    auth_session_cookie_name: str = Field(
        "docpilot_session", min_length=1, max_length=128
    )
    auth_session_ttl_seconds: int = Field(8 * 60 * 60, ge=300, le=30 * 24 * 60 * 60)

    @computed_field
    @property
    def auth_session_cookie_secure(self) -> bool:
        return self.app_env == "production"
