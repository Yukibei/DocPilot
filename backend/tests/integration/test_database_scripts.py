"""数据库运维脚本错误路径与端口选择测试。"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def script_root() -> Iterator[Path]:
    base = ROOT / "logs/test-tmp"
    base.mkdir(parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(prefix="database-scripts-", dir=base))
    try:
        for relative in (
            "scripts/backend/check.sh", "scripts/backend/db/common.sh",
            "scripts/backend/db/check.sh", "scripts/backend/db/rollback-one.sh",
            "scripts/backend/db/seed-dev.sh",
        ):
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, destination)
        (target / "backend/tests/integration").mkdir(parents=True)
        (target / "backend/tests/integration/test_database_schema.py").touch()
        (target / "backend/alembic.ini").touch()
        seed_module = target / "backend/migrations/seed/identity.py"
        seed_module.parent.mkdir(parents=True)
        seed_module.touch()
        yield target
    finally:
        shutil.rmtree(target, ignore_errors=True)


def _write_env(
    root: Path,
    *,
    port: str = "25432",
    app_env: str = "development",
    host: str = "127.0.0.1",
    database: str = "docpilot",
) -> None:
    env_dir = root / "deploy/compose"
    env_dir.mkdir(parents=True, exist_ok=True)
    (env_dir / ".env").write_text(
        f"APP_ENV={app_env}\nPOSTGRES_HOST={host}\nPOSTGRES_DB={database}\n"
        "POSTGRES_USER=docpilot\n"
        "POSTGRES_PASSWORD=0123456789abcdef0123456789abcdef\n"
        f"POSTGRES_PORT={port}\n",
        encoding="utf-8",
    )


def _fake_uv(root: Path) -> Path:
    executable = root / "fake-uv"
    executable.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"printf '%s' \"${DATABASE_URL:-}\" > ../captured-url.txt\n"
    )
    executable.chmod(0o755)
    return executable


def _run(
    root: Path,
    relative: str,
    uv: Path,
    *arguments: str,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    uv_relative = uv.relative_to(root).as_posix()
    uv_dir = Path(uv_relative).parent.as_posix()
    uv_name = Path(uv_relative).name
    command = (
        f'UV_BIN="$(cd {shlex.quote(uv_dir)} && pwd)/{shlex.quote(uv_name)}"; '
        f"export UV_BIN; bash {shlex.quote(relative)} "
        + " ".join(shlex.quote(argument) for argument in arguments)
    )
    return subprocess.run(
        ["bash", "-c", command], cwd=root, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False,
    )


@pytest.mark.parametrize("relative", ["scripts/backend/db/check.sh", "scripts/backend/db/rollback-one.sh"])
def test_database_scripts_report_missing_uv_in_chinese(script_root: Path, relative: str) -> None:
    _write_env(script_root)
    arguments = ("--yes",) if relative.endswith("rollback-one.sh") else ()
    result = _run(script_root, relative, script_root / "missing-uv", *arguments)
    assert result.returncode != 0
    assert "未检测到 uv" in result.stdout + result.stderr


@pytest.mark.parametrize("relative", ["scripts/backend/db/check.sh", "scripts/backend/db/rollback-one.sh"])
def test_database_scripts_report_missing_env_without_running_uv(script_root: Path, relative: str) -> None:
    fake_uv = _fake_uv(script_root)
    arguments = ("--yes",) if relative.endswith("rollback-one.sh") else ()
    result = _run(script_root, relative, fake_uv, *arguments)
    assert result.returncode != 0
    assert "缺少 deploy/compose/.env" in result.stdout + result.stderr
    assert not (script_root / "captured-url.txt").exists()


@pytest.mark.parametrize("relative", ["scripts/backend/db/check.sh", "scripts/backend/db/rollback-one.sh"])
def test_database_scripts_reject_malformed_env_without_running_uv(script_root: Path, relative: str) -> None:
    _write_env(script_root, port="错误端口")
    fake_uv = _fake_uv(script_root)
    arguments = ("--yes",) if relative.endswith("rollback-one.sh") else ()
    result = _run(script_root, relative, fake_uv, *arguments)
    assert result.returncode != 0
    assert "POSTGRES_PORT 必须是有效端口" in result.stdout + result.stderr
    assert not (script_root / "captured-url.txt").exists()


def test_database_check_uses_compose_port(script_root: Path) -> None:
    _write_env(script_root, port="25432")
    fake_uv = _fake_uv(script_root)
    result = _run(script_root, "scripts/backend/db/check.sh", fake_uv)
    assert result.returncode == 0
    captured = (script_root / "captured-url.txt").read_text(encoding="utf-8")
    assert "@127.0.0.1:25432/docpilot" in captured


@pytest.mark.parametrize("relative", ["scripts/backend/db/rollback-one.sh", "scripts/backend/db/seed-dev.sh"])
def test_destructive_database_scripts_require_yes(script_root: Path, relative: str) -> None:
    _write_env(script_root)
    fake_uv = _fake_uv(script_root)
    result = _run(script_root, relative, fake_uv)
    assert result.returncode != 0
    assert "--yes" in result.stdout + result.stderr
    assert not (script_root / "captured-url.txt").exists()


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"app_env": "production"}, "APP_ENV"),
        ({"host": "database.internal"}, "本机"),
        ({"database": "customer_data"}, "docpilot"),
    ],
)
@pytest.mark.parametrize("relative", ["scripts/backend/db/rollback-one.sh", "scripts/backend/db/seed-dev.sh"])
def test_destructive_database_scripts_reject_unsafe_targets(
    script_root: Path,
    relative: str,
    options: dict[str, str],
    message: str,
) -> None:
    _write_env(script_root, **options)
    fake_uv = _fake_uv(script_root)
    result = _run(script_root, relative, fake_uv, "--yes")
    assert result.returncode != 0
    assert message in result.stdout + result.stderr
    assert not (script_root / "captured-url.txt").exists()


def test_safe_seed_requires_explicit_admin_email(script_root: Path) -> None:
    _write_env(script_root)
    result = _run(script_root, "scripts/backend/db/seed-dev.sh", _fake_uv(script_root), "--yes")
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "DOCPILOT_ADMIN_EMAIL" in output
    assert not (script_root / "captured-url.txt").exists()


def test_seed_rejects_password_command_line_argument(script_root: Path) -> None:
    _write_env(script_root)
    result = _run(
        script_root,
        "scripts/backend/db/seed-dev.sh",
        _fake_uv(script_root),
        "--yes",
        "--admin-email",
        "admin@example.test",
        "--admin-password",
        "must-not-appear-in-process-list",
    )
    assert result.returncode != 0
    assert "--admin-password" in result.stdout + result.stderr
    assert not (script_root / "captured-url.txt").exists()
