"""身份认证 HTTP 路由。"""
from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status

from app.config import settings
from app.modules.identity.dependencies import get_current_user, get_identity_service
from app.modules.identity.schemas import (
    AuthMethodResponse,
    CurrentUser,
    CurrentUserResponse,
    LoginRequest,
)
from app.modules.identity.service import IdentityService, InvalidCredentialsError

router = APIRouter(prefix="/auth", tags=["identity"])


@router.get("/methods", response_model=list[AuthMethodResponse])
async def methods() -> list[AuthMethodResponse]:
    enabled: list[AuthMethodResponse] = []
    if settings.auth_password_enabled:
        enabled.append(AuthMethodResponse(method="password", label="密码登录"))
    if settings.auth_ldap_enabled and settings.auth_ldap_url:
        enabled.append(AuthMethodResponse(method="ldap", label="LDAP 登录"))
    if (
        settings.auth_oidc_enabled
        and settings.auth_oidc_issuer
        and settings.auth_oidc_client_id
    ):
        enabled.append(AuthMethodResponse(method="oidc", label="单点登录"))
    return enabled


@router.post("/login", response_model=CurrentUserResponse)
async def login(
    request: LoginRequest,
    response: Response,
    previous_token: str | None = Cookie(
        default=None, alias=settings.auth_session_cookie_name
    ),
    service: IdentityService = Depends(get_identity_service),
) -> CurrentUser:
    try:
        user, token = await service.login(
            username=request.username,
            password=request.password,
            previous_token=previous_token,
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误") from exc
    response.set_cookie(
        settings.auth_session_cookie_name,
        token,
        max_age=settings.auth_session_ttl_seconds,
        httponly=True,
        secure=settings.auth_session_cookie_secure,
        samesite="lax",
        path="/",
    )
    return user


@router.get("/me", response_model=CurrentUserResponse)
async def me(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    token: str | None = Cookie(default=None, alias=settings.auth_session_cookie_name),
    service: IdentityService = Depends(get_identity_service),
) -> None:
    await service.logout(token)
    response.delete_cookie(
        settings.auth_session_cookie_name,
        httponly=True,
        secure=settings.auth_session_cookie_secure,
        samesite="lax",
        path="/",
    )
