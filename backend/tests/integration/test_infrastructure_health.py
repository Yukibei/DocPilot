from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import pytest
from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parents[3]
EXPECTED_DEPENDENCIES = {
    "sqlalchemy[asyncio]",
    "asyncpg",
    "alembic",
    "redis",
    "boto3",
    "argon2-cffi",
    "itsdangerous",
}


class _Probe:
    def __init__(self, outcome: Literal["ok", "error"] = "ok") -> None:
        self._outcome = outcome

    async def check(self) -> None:
        if self._outcome == "error":
            raise ConnectionError("测试连接失败")


@pytest.fixture
def portable_tmp_path() -> Iterator[Path]:
    base_dir = PROJECT_ROOT / "logs/test-tmp"
    base_dir.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix="infra-", dir=base_dir))
    try:
        yield temporary_dir
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        try:
            base_dir.rmdir()
        except OSError:
            pass


def test_required_backend_dependencies_are_declared() -> None:
    pyproject = tomllib.loads(
        (PROJECT_ROOT / "backend/pyproject.toml").read_text(encoding="utf-8")
    )
    declared = {
        dependency.split(">=", 1)[0].split("==", 1)[0]
        for dependency in pyproject["project"]["dependencies"]
    }

    assert EXPECTED_DEPENDENCIES <= declared


def test_compose_defines_persistent_healthy_local_services() -> None:
    compose_path = PROJECT_ROOT / "deploy/compose/compose.yaml"
    env_example_path = PROJECT_ROOT / "deploy/compose/.env.example"

    compose = compose_path.read_text(encoding="utf-8")
    env_example = env_example_path.read_text(encoding="utf-8")

    for service in ("postgres:", "redis:", "minio:"):
        assert service in compose
    assert compose.count("healthcheck:") >= 3
    assert "127.0.0.1:" in compose
    assert "volumes:" in compose
    assert "POSTGRES_PASSWORD" in env_example
    assert "REDIS_PASSWORD" in env_example
    assert "MINIO_ROOT_PASSWORD" in env_example
    assert "change-me" in env_example
    assert "change-me" not in compose
    assert "minio/minio:RELEASE.2025-09-07T16-13-09Z" in compose
    assert "minio/mc:RELEASE.2025-08-13T08-35-41Z" in compose
    assert ":latest" not in compose


def test_health_client_aggregates_successful_probes() -> None:
    from app.infrastructure.health import InfrastructureHealthClient

    client = InfrastructureHealthClient(
        database=_Probe(),
        redis=_Probe(),
        storage=_Probe(),
    )

    result = asyncio.run(client.check_all())

    assert result.database == "ok"
    assert result.redis == "ok"
    assert result.storage == "ok"
    assert result.is_healthy is True
    assert result.failures == ()


def test_health_client_returns_typed_failure_without_secret_details() -> None:
    from app.infrastructure.health import InfrastructureHealthClient

    client = InfrastructureHealthClient(
        database=_Probe(),
        redis=_Probe("error"),
        storage=_Probe(),
    )

    result = asyncio.run(client.check_all())

    assert result.redis == "error"
    assert result.is_healthy is False
    assert result.failures[0].component == "redis"
    assert result.failures[0].error_type == "ConnectionError"
    assert "测试连接失败" not in repr(result)


@pytest.mark.parametrize("script_name", ["start.sh", "stop.sh", "health.sh"])
def test_infra_scripts_report_unavailable_daemon_in_chinese(
    portable_tmp_path: Path,
    script_name: str,
) -> None:
    script_source = PROJECT_ROOT / f"scripts/infra/{script_name}"
    script_target = portable_tmp_path / f"scripts/infra/{script_name}"
    script_target.parent.mkdir(parents=True)
    shutil.copy2(script_source, script_target)
    shutil.copy2(
        PROJECT_ROOT / "scripts/infra/common.sh",
        script_target.parent / "common.sh",
    )
    compose_dir = portable_tmp_path / "deploy/compose"
    compose_dir.mkdir(parents=True)
    (compose_dir / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    (compose_dir / ".env").write_text("MODE=test\n", encoding="utf-8")
    fake_docker = portable_tmp_path / "fake-docker.exe"
    fake_docker.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"if [[ \"${1:-}\" == \"info\" ]]; then exit 7; fi\n"
        b"for arg in \"$@\"; do [[ \"$arg\" == /mnt/* ]] && exit 9; done\n"
        b"exit 0\n"
    )
    fake_docker.chmod(0o755)
    relative_script = script_target.relative_to(PROJECT_ROOT).as_posix()
    relative_docker = fake_docker.relative_to(PROJECT_ROOT).as_posix()

    result = subprocess.run(
        ["bash", "-c", f'DOCKER_BIN="{relative_docker}" bash "{relative_script}"'],
        cwd=PROJECT_ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode != 0
    assert "Docker 服务不可用" in result.stdout + result.stderr


def test_health_script_validates_compose_without_running_daemon(
    portable_tmp_path: Path,
) -> None:
    script_dir = portable_tmp_path / "scripts/infra"
    script_dir.mkdir(parents=True)
    for name in ("health.sh", "common.sh"):
        shutil.copy2(PROJECT_ROOT / f"scripts/infra/{name}", script_dir / name)
    compose_dir = portable_tmp_path / "deploy/compose"
    compose_dir.mkdir(parents=True)
    (compose_dir / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    (compose_dir / ".env").write_text("MODE=test\n", encoding="utf-8")
    fake_docker = portable_tmp_path / "fake-docker.exe"
    fake_docker.write_bytes(
        b"#!/usr/bin/env bash\n"
        b"if [[ \"${1:-}\" == \"info\" ]]; then exit 7; fi\n"
        b"for arg in \"$@\"; do [[ \"$arg\" == /mnt/* ]] && exit 9; done\n"
        b"exit 0\n"
    )
    fake_docker.chmod(0o755)

    result = subprocess.run(
        [
            "bash",
            "-c",
            (
                f'DOCKER_BIN="{fake_docker.relative_to(PROJECT_ROOT).as_posix()}" '
                f'bash "{(script_dir / "health.sh").relative_to(PROJECT_ROOT).as_posix()}" '
                "--config-only"
            ),
        ],
        cwd=PROJECT_ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 0
    assert "Compose 配置有效" in result.stdout


def test_start_script_waits_for_core_then_runs_bucket_init(
    portable_tmp_path: Path,
) -> None:
    script_dir = portable_tmp_path / "scripts/infra"
    script_dir.mkdir(parents=True)
    for name in ("start.sh", "common.sh"):
        shutil.copy2(PROJECT_ROOT / f"scripts/infra/{name}", script_dir / name)
    compose_dir = portable_tmp_path / "deploy/compose"
    compose_dir.mkdir(parents=True)
    (compose_dir / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    (compose_dir / ".env").write_text("MODE=test\n", encoding="utf-8")
    calls_path = portable_tmp_path / "calls.log"
    calls_relative = calls_path.relative_to(PROJECT_ROOT).as_posix()
    fake_docker = portable_tmp_path / "fake-docker"
    fake_docker.write_bytes(
        (
            "#!/usr/bin/env bash\n"
            f"printf '%s\\n' \"$*\" >> \"{calls_relative}\"\n"
            "[[ \"${1:-}\" == \"info\" ]] && exit 0\n"
            "[[ \"$*\" == *\" config --quiet\" ]] && exit 0\n"
            "[[ \"$*\" == *\" up -d --wait postgres redis minio\" ]] && exit 0\n"
            "[[ \"$*\" == *\" up --no-deps minio-init\" ]] && exit 0\n"
            "exit 7\n"
        ).encode("utf-8")
    )
    fake_docker.chmod(0o755)
    script_relative = (script_dir / "start.sh").relative_to(PROJECT_ROOT).as_posix()
    docker_relative = fake_docker.relative_to(PROJECT_ROOT).as_posix()

    result = subprocess.run(
        ["bash", "-c", f'DOCKER_BIN="{docker_relative}" bash "{script_relative}"'],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    calls = calls_path.read_text(encoding="utf-8")
    assert result.returncode == 0
    assert "up -d --wait postgres redis minio" in calls
    assert "up --no-deps minio-init" in calls


@pytest.mark.skipif(
    os.getenv("RUN_INFRA_INTEGRATION") != "1",
    reason="仅在 Docker 基础设施已启动时执行真实联调",
)
def test_live_infrastructure_health() -> None:
    from app.infrastructure.database.health import DatabaseHealthProbe
    from app.infrastructure.health import InfrastructureHealthClient
    from app.infrastructure.queue.health import RedisHealthProbe
    from app.infrastructure.storage.health import StorageHealthProbe

    database_url = make_url(os.environ["DATABASE_URL"])
    redis_url = urlsplit(os.environ["REDIS_URL"])
    assert database_url.drivername == "postgresql+asyncpg"
    assert database_url.host == "127.0.0.1"
    assert len(database_url.password or "") >= 32
    assert redis_url.hostname == "127.0.0.1"
    assert len(redis_url.password or "") >= 32
    assert len(os.environ["MINIO_ROOT_PASSWORD"]) >= 32

    client = InfrastructureHealthClient(
        database=DatabaseHealthProbe(os.environ["DATABASE_URL"]),
        redis=RedisHealthProbe(os.environ["REDIS_URL"]),
        storage=StorageHealthProbe(
            endpoint_url=os.environ["STORAGE_ENDPOINT_URL"],
            access_key=os.environ["MINIO_ROOT_USER"],
            secret_key=os.environ["MINIO_ROOT_PASSWORD"],
        ),
    )

    result = asyncio.run(client.check_all())

    assert result.database == "ok", result.failures
    assert result.redis == "ok", result.failures
    assert result.storage == "ok", result.failures
