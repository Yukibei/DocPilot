"""应用工厂的路由与配置契约。"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.config import Settings, settings
from app.core.config import ApplicationSettings
from app.main import app, create_app
from tests.core.app_factory_support import BACKEND_ROOT


def test_create_app_keeps_legacy_and_v2_routes() -> None:
    application = create_app()
    paths = set(application.openapi()["paths"])

    assert isinstance(application, FastAPI)
    assert application is not create_app()
    assert app is not application
    assert "/api/health" in paths
    assert "/api/v2/health" in paths
    assert "/api/sessions" in paths
    assert "/api/sessions/{sid}/files" in paths
    assert "/api/sessions/{sid}/chat" in paths
    assert "/api/sessions/{sid}/plans/{pid}/confirm" in paths
    assert "/api/sessions/{sid}/template/detect" in paths
    assert "/api/v2/spaces/{space_id}/tenders" in paths
    assert "/api/v2/spaces/{space_id}/tenders/preview" in paths
    assert "/api/v2/spaces/{space_id}/tenders/preview/{task_id}" in paths


def test_v2_health_and_legacy_health_are_available() -> None:
    client = TestClient(create_app())

    v2_response = client.get("/api/v2/health")
    legacy_response = client.get("/api/health")

    assert v2_response.status_code == 200
    assert v2_response.json() == {"status": "ok"}
    assert legacy_response.status_code == 200
    assert legacy_response.json()["code"] == 0


def test_cors_uses_typed_origins_and_rejects_wildcard_with_credentials() -> None:
    application = create_app()
    cors = next(
        middleware
        for middleware in application.user_middleware
        if middleware.cls is CORSMiddleware
    )

    assert isinstance(settings.allowed_origins, tuple)
    assert settings.allowed_origins
    assert "*" not in settings.allowed_origins
    assert cors.kwargs["allow_origins"] == list(settings.allowed_origins)
    assert cors.kwargs["allow_credentials"] is settings.allow_credentials

    with pytest.raises(ValidationError):
        ApplicationSettings(
            _env_file=None,
            allowed_origins=("*",),
            allow_credentials=True,
        )


def test_workspace_path_access_does_not_create_business_directory(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    isolated_settings = Settings(_env_file=None, workspace_dir=str(workspace))

    assert isolated_settings.workspace == workspace
    assert not workspace.exists()


def test_static_frontend_mount_stays_after_api_routes() -> None:
    application = create_app()
    concrete_routes = [
        route
        for route in application.routes
        if hasattr(route, "path") and hasattr(route, "name")
    ]

    if (BACKEND_ROOT.parent / "frontend" / "dist").exists():
        assert concrete_routes[-1].name == "frontend"
        assert concrete_routes[-1].path in {"", "/"}


def test_identity_dependencies_have_no_import_time_engine() -> None:
    from app.modules.identity import dependencies

    assert not hasattr(dependencies, "_ENGINE")
    assert not hasattr(dependencies, "_SESSION_FACTORY")
