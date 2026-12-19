from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def portable_tmp_path() -> Iterator[Path]:
    base_dir = PROJECT_ROOT / "logs/test-tmp"
    base_dir.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix="infra-quality-", dir=base_dir))
    try:
        yield temporary_dir
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)


def _copy_script(name: str, temporary_root: Path) -> Path:
    source = PROJECT_ROOT / f"scripts/infra/{name}"
    target = temporary_root / f"scripts/infra/{name}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target


def _run_with_docker(script: Path, docker: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    relative_script = script.relative_to(PROJECT_ROOT).as_posix()
    relative_docker = docker.relative_to(PROJECT_ROOT).as_posix()
    quoted_arguments = " ".join(arguments)
    return subprocess.run(
        [
            "bash",
            "-c",
            f'DOCKER_BIN="{relative_docker}" bash "{relative_script}" {quoted_arguments}',
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_start_fails_safely_when_local_env_is_missing(portable_tmp_path: Path) -> None:
    start = _copy_script("start.sh", portable_tmp_path)
    _copy_script("common.sh", portable_tmp_path)
    compose_dir = portable_tmp_path / "deploy/compose"
    compose_dir.mkdir(parents=True)
    (compose_dir / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    fake_docker = portable_tmp_path / "fake-docker"
    fake_docker.write_bytes(b"#!/usr/bin/env bash\nexit 99\n")
    fake_docker.chmod(0o755)

    result = _run_with_docker(start, fake_docker)

    assert result.returncode != 0
    assert "scripts/infra/init-env.sh" in result.stdout + result.stderr
    assert "change-me" not in result.stdout + result.stderr


def test_init_env_generates_unlogged_random_credentials(portable_tmp_path: Path) -> None:
    source = PROJECT_ROOT / "scripts/infra/init-env.sh"
    assert source.exists()
    script = _copy_script("init-env.sh", portable_tmp_path)

    result = subprocess.run(
        ["bash", script.relative_to(PROJECT_ROOT).as_posix()],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    env_path = portable_tmp_path / "deploy/compose/.env"
    content = env_path.read_text(encoding="utf-8")
    secrets = [
        line.split("=", 1)[1]
        for line in content.splitlines()
        if line.startswith(("POSTGRES_PASSWORD=", "REDIS_PASSWORD=", "MINIO_ROOT_PASSWORD="))
    ]
    assert result.returncode == 0
    assert len(secrets) == 3
    assert all(len(secret) >= 32 for secret in secrets)
    assert all(secret not in result.stdout + result.stderr for secret in secrets)
    assert "change-me" not in content


def test_compose_and_env_are_locked_to_reproducible_safe_defaults() -> None:
    compose = (PROJECT_ROOT / "deploy/compose/compose.yaml").read_text(encoding="utf-8")
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")

    assert "postgres:16.14-alpine" in compose
    assert "redis:7.4.9-alpine" in compose
    assert "deploy/compose/.env" in gitignore


def test_real_docker_compose_config_parses_project_yaml() -> None:
    docker_lookup = subprocess.run(
        ["bash", "-lc", "command -v docker || command -v docker.exe"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if docker_lookup.returncode != 0 or not docker_lookup.stdout.strip():
        pytest.skip("未检测到 docker 或 docker.exe，跳过真实 Compose 解析")
    docker_bin = docker_lookup.stdout.strip()
    result = subprocess.run(
        [
            "bash",
            "-c",
            f'INFRA_ENV_FILE="deploy/compose/.env.example" DOCKER_BIN="{docker_bin}" '
            "bash scripts/infra/health.sh --config-only",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 0
    assert "Compose 配置有效" in result.stdout


def test_compose_config_failure_is_propagated(portable_tmp_path: Path) -> None:
    health = _copy_script("health.sh", portable_tmp_path)
    _copy_script("common.sh", portable_tmp_path)
    compose_dir = portable_tmp_path / "deploy/compose"
    compose_dir.mkdir(parents=True)
    (compose_dir / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    (compose_dir / ".env").write_text("MODE=test\n", encoding="utf-8")
    fake_docker = portable_tmp_path / "fake-docker"
    fake_docker.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"[[ \"${1:-}\" == \"info\" ]] && exit 0\n"
        b"[[ \"$*\" == \"compose --env-file \"*\" -f \"*\" config --quiet\" ]] || exit 19\n"
        b"exit 23\n"
    )
    fake_docker.chmod(0o755)

    result = _run_with_docker(health, fake_docker, "--config-only")

    assert result.returncode == 23


def test_live_check_builds_private_urls_inside_script(portable_tmp_path: Path) -> None:
    source = PROJECT_ROOT / "scripts/infra/live-check.sh"
    assert source.exists()
    script = portable_tmp_path / "scripts/infra/live-check.sh"
    script.parent.mkdir(parents=True)
    shutil.copy2(source, script)
    backend_check = portable_tmp_path / "scripts/backend/check.sh"
    backend_check.parent.mkdir(parents=True)
    backend_check.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"[[ \"$DATABASE_URL\" == \"postgresql+asyncpg://docpilot:pppppppppppppppppppppppppppppppp@127.0.0.1:15432/docpilot\" ]] || exit 11\n"
        b"[[ \"$REDIS_URL\" == \"redis://:rrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr@127.0.0.1:16379/0\" ]] || exit 12\n"
        b"[[ \"$STORAGE_ENDPOINT_URL\" == \"http://127.0.0.1:19000\" ]] || exit 13\n"
        b"[[ \"$NO_PROXY\" == *\"127.0.0.1\"* ]] || exit 14\n"
        b"printf 'live-check-called\\n'\n"
    )
    backend_check.chmod(0o755)
    logs_dir = portable_tmp_path / "logs"
    logs_dir.mkdir()
    (logs_dir / "backend-check.log").write_text("fake-live-green\n", encoding="utf-8")
    env_dir = portable_tmp_path / "deploy/compose"
    env_dir.mkdir(parents=True)
    (env_dir / ".env").write_text(
        "POSTGRES_DB=docpilot\nPOSTGRES_USER=docpilot\n"
        "POSTGRES_PASSWORD=pppppppppppppppppppppppppppppppp\nPOSTGRES_PORT=15432\n"
        "REDIS_PASSWORD=rrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr\nREDIS_PORT=16379\n"
        "MINIO_ROOT_USER=docpilot\nMINIO_ROOT_PASSWORD=mmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmm\n"
        "MINIO_API_PORT=19000\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", script.relative_to(PROJECT_ROOT).as_posix()],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 0
    assert "live-check-called" in result.stdout
    assert "pppppppppppppppppppppppppppppppp" not in result.stdout + result.stderr
    assert "rrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr" not in result.stdout + result.stderr
    assert "mmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmm" not in result.stdout + result.stderr


def test_live_check_reports_missing_env_in_chinese(portable_tmp_path: Path) -> None:
    source = PROJECT_ROOT / "scripts/infra/live-check.sh"
    assert source.exists()
    script = portable_tmp_path / "scripts/infra/live-check.sh"
    script.parent.mkdir(parents=True)
    shutil.copy2(source, script)

    result = subprocess.run(
        ["bash", script.relative_to(PROJECT_ROOT).as_posix()],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode != 0
    assert "缺少 deploy/compose/.env" in result.stdout + result.stderr


def test_live_check_rejects_malformed_env_without_secret(
    portable_tmp_path: Path,
) -> None:
    source = PROJECT_ROOT / "scripts/infra/live-check.sh"
    assert source.exists()
    script = portable_tmp_path / "scripts/infra/live-check.sh"
    script.parent.mkdir(parents=True)
    shutil.copy2(source, script)
    env_dir = portable_tmp_path / "deploy/compose"
    env_dir.mkdir(parents=True)
    (env_dir / ".env").write_text(
        "POSTGRES_DB=docpilot\nPOSTGRES_USER=docpilot\n"
        "POSTGRES_PASSWORD=must-not-leak-must-not-leak-1234\n"
        "POSTGRES_PORT=not-a-port\n"
        "REDIS_PASSWORD=rrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr\nREDIS_PORT=16379\n"
        "MINIO_ROOT_USER=docpilot\n"
        "MINIO_ROOT_PASSWORD=mmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmm\n"
        "MINIO_API_PORT=19000\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", script.relative_to(PROJECT_ROOT).as_posix()],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode != 0
    assert "环境变量格式无效" in result.stdout + result.stderr
    assert "must-not-leak-must-not-leak-1234" not in result.stdout + result.stderr
