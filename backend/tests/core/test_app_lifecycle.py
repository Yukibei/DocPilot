"""应用导入、副作用与生命周期契约。"""
from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
import uvicorn

from app.core import logging as logging_config
from app.main import create_app
from app.services.store import Store, store
from tests.core.app_factory_support import BACKEND_ROOT, snapshot_tree


def test_importing_main_does_not_create_business_directory(tmp_path: Path) -> None:
    workspace = tmp_path / "import-workspace"
    environment = os.environ.copy()
    environment["WORKSPACE_DIR"] = str(workspace)

    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=BACKEND_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert not workspace.exists()


def test_importing_main_does_not_configure_logging(tmp_path: Path) -> None:
    log_dir = tmp_path / "import-logs"
    log_dir.mkdir()
    (log_dir / "sentinel.log").write_text("unchanged", encoding="utf-8")
    script = f"""
import logging
from pathlib import Path
from app.core.logging import LoggingSettings

log_dir = Path({str(log_dir)!r})
def snapshot():
    return tuple(sorted(
        (path.relative_to(log_dir).as_posix(), path.stat().st_mtime_ns, path.read_bytes())
        for path in log_dir.rglob('*') if path.is_file()
    ))

LoggingSettings.for_project = classmethod(lambda cls: cls.from_log_dir(log_dir))
root = logging.getLogger()
handlers_before = tuple(root.handlers)
level_before = root.level
logs_before = snapshot()
import app.main
assert tuple(root.handlers) == handlers_before
assert root.level == level_before
assert snapshot() == logs_before
"""

    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_run_entry_configures_logging_before_uvicorn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        logging_config,
        "configure_logging",
        lambda service: calls.append(f"logging:{service}"),
    )
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append("uvicorn"))

    runpy.run_path(str(BACKEND_ROOT / "run.py"), run_name="__main__")

    assert calls == ["logging:api", "uvicorn"]


def test_importing_main_does_not_modify_existing_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "existing-workspace"
    broken_session = workspace / "broken_session"
    broken_file = broken_session / "file_a"
    broken_file.mkdir(parents=True)
    (broken_session / "meta.json").write_text("{bad json", encoding="utf-8")
    (broken_file / "v1.docx").write_bytes(b"not-a-real-docx")
    expired_session = workspace / "expired_session"
    expired_session.mkdir()
    expired_meta = expired_session / "meta.json"
    expired_meta.write_text(
        json.dumps(
            {
                "session_id": "expired_session",
                "updated_at": 0.0,
                "files": [],
                "assets": [],
                "messages": [],
                "plans": [],
            }
        ),
        encoding="utf-8",
    )
    old_timestamp = time.time() - 7200
    os.utime(expired_meta, (old_timestamp, old_timestamp))
    before = snapshot_tree(workspace)
    environment = os.environ.copy()
    environment["WORKSPACE_DIR"] = str(workspace)
    environment["SESSION_TTL_HOURS"] = "1"

    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=BACKEND_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert snapshot_tree(workspace) == before


@dataclass(slots=True)
class InitializeCalls:
    load: int = 0
    cleanup: int = 0


def test_store_initialize_is_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = InitializeCalls()
    monkeypatch.setattr(Store, "_load_sessions", lambda self: _increment_load(calls))
    monkeypatch.setattr(Store, "cleanup_stale", lambda self: _increment_cleanup(calls))
    isolated_store = Store()

    isolated_store.initialize()
    isolated_store.initialize()

    assert calls == InitializeCalls(load=1, cleanup=1)


def _increment_load(calls: InitializeCalls) -> None:
    calls.load += 1


def _increment_cleanup(calls: InitializeCalls) -> None:
    calls.cleanup += 1


def test_lifespan_initializes_legacy_store(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def initialize() -> None:
        nonlocal calls
        calls += 1

    monkeypatch.setattr(store, "initialize", initialize)

    with TestClient(create_app()) as client:
        assert client.get("/api/v2/health").status_code == 200

    assert calls == 1


def test_lifespan_owns_database_engine_and_disposes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.infrastructure.database import session as database_session

    events: list[str] = []

    class FakeEngine:
        async def dispose(self) -> None:
            events.append("dispose")

    fake_engine = FakeEngine()
    fake_factory = object()
    monkeypatch.setattr(
        database_session, "create_database_engine", lambda configured: fake_engine
    )
    monkeypatch.setattr(
        database_session, "create_session_factory", lambda engine: fake_factory
    )
    application = create_app()

    with TestClient(application):
        assert application.state.database_engine is fake_engine
        assert application.state.database_session_factory is fake_factory

    assert events == ["dispose"]
