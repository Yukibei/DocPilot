"""后端与数据库运维脚本契约。"""
from __future__ import annotations

import os
from pathlib import Path

from conftest import PROJECT_ROOT, copy_script, run_script


def test_backend_check_reports_missing_uv_in_chinese(portable_tmp_path: Path) -> None:
    script = copy_script("scripts/backend/check.sh", portable_tmp_path)
    (portable_tmp_path / "backend/app").mkdir(parents=True)
    (portable_tmp_path / "backend/tests").mkdir(parents=True)
    env = os.environ.copy()
    env["UV_BIN"] = "logs/test-tmp/definitely-missing-uv"

    result = run_script(script, env=env)

    assert result.returncode != 0
    assert "未检测到 uv" in result.stdout + result.stderr


def test_backend_start_loads_compose_database_when_not_explicit(
    portable_tmp_path: Path,
) -> None:
    script = copy_script("scripts/backend/start.sh", portable_tmp_path)
    copy_script("scripts/backend/db/common.sh", portable_tmp_path)
    (portable_tmp_path / "backend").mkdir()
    compose_env = portable_tmp_path / "deploy/compose/.env"
    compose_env.parent.mkdir(parents=True)
    compose_env.write_text(
        "APP_ENV=test\nPOSTGRES_HOST=127.0.0.1\nPOSTGRES_DB=docpilot\n"
        "POSTGRES_USER=docpilot\nPOSTGRES_PASSWORD=start-secret\n"
        "POSTGRES_PORT=25432\n",
        encoding="utf-8",
    )
    fake_uv = portable_tmp_path / "fake-uv"
    fake_uv.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"printf '%s\\n' \"${DATABASE_URL:-}\" > ../captured-start-database.txt\n"
        b"printf '%s\\n' \"${WSLENV:-}\" > ../captured-start-wslenv.txt\n"
    )
    fake_uv.chmod(0o755)
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    env["UV_BIN"] = fake_uv.relative_to(PROJECT_ROOT).as_posix()

    result = run_script(script, env=env)

    assert result.returncode == 0, result.stdout + result.stderr
    captured = (portable_tmp_path / "captured-start-database.txt").read_text()
    assert captured == (
        "postgresql+asyncpg://docpilot:start-secret@127.0.0.1:25432/docpilot\n"
    )
    assert "DATABASE_URL" in (
        portable_tmp_path / "captured-start-wslenv.txt"
    ).read_text()
    assert "start-secret" not in result.stdout + result.stderr


def test_backend_check_integration_enables_live_infrastructure(
    portable_tmp_path: Path,
) -> None:
    script = copy_script("scripts/backend/check.sh", portable_tmp_path)
    (portable_tmp_path / "backend/tests/integration").mkdir(parents=True)
    fake_uv = portable_tmp_path / "fake-uv"
    fake_uv.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"printf 'RUN_INFRA_INTEGRATION=%s\\n' \"${RUN_INFRA_INTEGRATION:-}\" > ../capture.txt\n"
        b"printf 'WSLENV=%s\\n' \"${WSLENV:-}\" >> ../capture.txt\n"
        b"printf '%s\\n' \"$@\" >> ../capture.txt\n"
    )
    fake_uv.chmod(0o755)
    env = os.environ.copy()
    env["UV_BIN"] = fake_uv.relative_to(PROJECT_ROOT).as_posix()
    env["DATABASE_URL"] = "postgresql+asyncpg://explicit/probe"
    env["WSLENV"] = "DATABASE_URL"

    result = run_script(
        script,
        env=env,
        arguments=("--integration", "backend/tests/integration/test_probe.py"),
    )

    captured = (portable_tmp_path / "capture.txt").read_text(encoding="utf-8")
    assert result.returncode == 0
    assert "RUN_INFRA_INTEGRATION=1" in captured
    assert "tests/integration/test_probe.py" in captured
    for variable in (
        "RUN_INFRA_INTEGRATION", "DATABASE_URL", "REDIS_URL",
        "STORAGE_ENDPOINT_URL", "MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD",
        "NO_PROXY", "no_proxy",
    ):
        assert variable in captured


def test_backend_check_integration_loads_compose_database_when_not_explicit(
    portable_tmp_path: Path,
) -> None:
    script = copy_script("scripts/backend/check.sh", portable_tmp_path)
    copy_script("scripts/backend/db/common.sh", portable_tmp_path)
    (portable_tmp_path / "backend/tests/integration").mkdir(parents=True)
    compose_env = portable_tmp_path / "deploy/compose/.env"
    compose_env.parent.mkdir(parents=True)
    compose_env.write_text(
        "APP_ENV=test\nPOSTGRES_HOST=127.0.0.1\nPOSTGRES_DB=docpilot\n"
        "POSTGRES_USER=docpilot\nPOSTGRES_PASSWORD=integration-secret\n"
        "POSTGRES_PORT=25432\n",
        encoding="utf-8",
    )
    fake_uv = portable_tmp_path / "fake-uv"
    fake_uv.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"printf '%s\\n' \"${DATABASE_URL:-}\" > ../captured-database.txt\n"
        b"printf '%s\\n' \"${WSLENV:-}\" > ../captured-wslenv.txt\n"
    )
    fake_uv.chmod(0o755)
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    env["UV_BIN"] = fake_uv.relative_to(PROJECT_ROOT).as_posix()

    result = run_script(
        script,
        env=env,
        arguments=("--integration", "backend/tests/integration/test_probe.py"),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (portable_tmp_path / "captured-database.txt").read_text() == (
        "postgresql+asyncpg://docpilot:integration-secret@127.0.0.1:25432/docpilot\n"
    )
    assert "DATABASE_URL" in (portable_tmp_path / "captured-wslenv.txt").read_text()
    assert "integration-secret" not in result.stdout + result.stderr


def test_backend_check_integration_prefers_explicit_database_url(
    portable_tmp_path: Path,
) -> None:
    script = copy_script("scripts/backend/check.sh", portable_tmp_path)
    copy_script("scripts/backend/db/common.sh", portable_tmp_path)
    (portable_tmp_path / "backend/tests/integration").mkdir(parents=True)
    fake_uv = portable_tmp_path / "fake-uv"
    fake_uv.write_bytes(
        b"#!/usr/bin/env bash\nprintf '%s' \"${DATABASE_URL:-}\" > ../captured.txt\n"
    )
    fake_uv.chmod(0o755)
    env = os.environ.copy()
    env["DATABASE_URL"] = "postgresql+asyncpg://explicit/value"
    env["WSLENV"] = "DATABASE_URL"
    env["UV_BIN"] = fake_uv.relative_to(PROJECT_ROOT).as_posix()

    result = run_script(
        script,
        env=env,
        arguments=("--integration", "backend/tests/integration/test_probe.py"),
    )

    assert result.returncode == 0
    assert (portable_tmp_path / "captured.txt").read_text() == env["DATABASE_URL"]


def test_backend_check_integration_loads_storage_env_with_explicit_database(
    portable_tmp_path: Path,
) -> None:
    script = copy_script("scripts/backend/check.sh", portable_tmp_path)
    copy_script("scripts/backend/db/common.sh", portable_tmp_path)
    (portable_tmp_path / "backend/tests/integration").mkdir(parents=True)
    compose_env = portable_tmp_path / "deploy/compose/.env"
    compose_env.parent.mkdir(parents=True)
    compose_env.write_text(
        "APP_ENV=test\nPOSTGRES_HOST=127.0.0.1\nPOSTGRES_DB=docpilot\n"
        "POSTGRES_USER=docpilot\nPOSTGRES_PASSWORD=compose-database-secret\n"
        "POSTGRES_PORT=25432\nREDIS_PASSWORD=redis-secret\nREDIS_PORT=26379\n"
        "MINIO_ROOT_USER=docpilot\nMINIO_ROOT_PASSWORD=minio-secret\n"
        "MINIO_API_PORT=29000\nMINIO_BUCKET=docpilot\n",
        encoding="utf-8",
    )
    fake_uv = portable_tmp_path / "fake-uv"
    fake_uv.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"printf 'DATABASE_URL=%s\\n' \"${DATABASE_URL:-}\" > ../captured-env.txt\n"
        b"printf 'STORAGE_ENDPOINT_URL=%s\\n' \"${STORAGE_ENDPOINT_URL:-}\" >> ../captured-env.txt\n"
        b"printf 'MINIO_ROOT_USER=%s\\n' \"${MINIO_ROOT_USER:-}\" >> ../captured-env.txt\n"
    )
    fake_uv.chmod(0o755)
    env = os.environ.copy()
    env["DATABASE_URL"] = "postgresql+asyncpg://explicit/value"
    env["WSLENV"] = "DATABASE_URL"
    env.pop("STORAGE_ENDPOINT_URL", None)
    env.pop("MINIO_ROOT_USER", None)
    env.pop("MINIO_ROOT_PASSWORD", None)
    env["UV_BIN"] = fake_uv.relative_to(PROJECT_ROOT).as_posix()

    result = run_script(
        script,
        env=env,
        arguments=("--integration", "backend/tests/integration/test_probe.py"),
    )

    captured = (portable_tmp_path / "captured-env.txt").read_text(encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DATABASE_URL=postgresql+asyncpg://explicit/value" in captured
    assert "STORAGE_ENDPOINT_URL=http://127.0.0.1:29000" in captured
    assert "MINIO_ROOT_USER=docpilot" in captured


def test_backend_check_integration_reports_missing_compose_env_in_chinese(
    portable_tmp_path: Path,
) -> None:
    script = copy_script("scripts/backend/check.sh", portable_tmp_path)
    copy_script("scripts/backend/db/common.sh", portable_tmp_path)
    (portable_tmp_path / "backend/tests/integration").mkdir(parents=True)
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    env["UV_BIN"] = "logs/test-tmp/definitely-missing-uv"

    result = run_script(
        script,
        env=env,
        arguments=("--integration", "backend/tests/integration/test_probe.py"),
    )

    assert result.returncode != 0
    assert "缺少 deploy/compose/.env" in result.stdout + result.stderr


def test_database_scripts_report_missing_uv_in_chinese(portable_tmp_path: Path) -> None:
    migrate = copy_script("scripts/backend/db/migrate.sh", portable_tmp_path)
    (portable_tmp_path / "backend").mkdir()
    (portable_tmp_path / "backend/alembic.ini").touch()
    env = os.environ.copy()
    env["UV_BIN"] = "logs/test-tmp/definitely-missing-uv"

    result = run_script(migrate, env=env)

    assert result.returncode != 0
    assert "未检测到 uv" in result.stdout + result.stderr
