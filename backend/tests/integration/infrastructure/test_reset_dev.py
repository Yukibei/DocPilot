from __future__ import annotations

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
    temporary_dir = Path(tempfile.mkdtemp(prefix="reset-dev-", dir=base_dir))
    try:
        yield temporary_dir
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)


def _prepare(temporary_root: Path, docker_body: bytes) -> tuple[Path, Path, Path]:
    reset_source = PROJECT_ROOT / "scripts/infra/reset-dev.sh"
    assert reset_source.exists()
    script_dir = temporary_root / "scripts/infra"
    script_dir.mkdir(parents=True)
    reset = script_dir / "reset-dev.sh"
    common = script_dir / "common.sh"
    shutil.copy2(reset_source, reset)
    shutil.copy2(PROJECT_ROOT / "scripts/infra/common.sh", common)
    compose_dir = temporary_root / "deploy/compose"
    compose_dir.mkdir(parents=True)
    (compose_dir / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
    (compose_dir / ".env").write_text("MODE=test\n", encoding="utf-8")
    calls = temporary_root / "calls.log"
    docker = temporary_root / "fake-docker"
    docker.write_bytes(docker_body)
    docker.chmod(0o755)
    return reset, docker, calls


def _run(reset: Path, docker: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    reset_relative = reset.relative_to(PROJECT_ROOT).as_posix()
    docker_relative = docker.relative_to(PROJECT_ROOT).as_posix()
    return subprocess.run(
        [
            "bash",
            "-c",
            f'DOCKER_BIN="{docker_relative}" bash "{reset_relative}" '
            + " ".join(arguments),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_reset_dev_requires_explicit_confirmation(portable_tmp_path: Path) -> None:
    calls_relative = (portable_tmp_path / "calls.log").relative_to(PROJECT_ROOT).as_posix()
    reset, docker, calls = _prepare(
        portable_tmp_path,
        (
            "#!/usr/bin/env bash\n"
            f"printf called > \"{calls_relative}\"\n"
            "exit 99\n"
        ).encode("utf-8"),
    )

    result = _run(reset, docker)

    assert result.returncode != 0
    assert "--yes" in result.stdout + result.stderr
    assert not calls.exists()


def test_reset_dev_rejects_unexpected_compose_project(
    portable_tmp_path: Path,
) -> None:
    calls_relative = (portable_tmp_path / "calls.log").relative_to(PROJECT_ROOT).as_posix()
    reset, docker, calls = _prepare(
        portable_tmp_path,
        (
            "#!/usr/bin/env bash\n"
            f"printf '%s\\n' \"$*\" >> \"{calls_relative}\"\n"
            "[[ \"${1:-}\" == \"info\" ]] && exit 0\n"
            "[[ \"$*\" == *\"config --format json\"* ]] && "
            "printf '{\"name\":\"other-project\"}' && exit 0\n"
            "[[ \"$*\" == *\"config --services\"* ]] && "
            "printf 'postgres\\nredis\\nminio\\nminio-init\\n' && exit 0\n"
            "exit 0\n"
        ).encode("utf-8"),
    )

    result = _run(reset, docker, "--yes")

    assert result.returncode != 0
    assert "项目标识不匹配" in result.stdout + result.stderr
    assert "down --volumes" not in calls.read_text(encoding="utf-8")


def test_reset_dev_deletes_only_validated_project_resources(
    portable_tmp_path: Path,
) -> None:
    calls_relative = (portable_tmp_path / "calls.log").relative_to(PROJECT_ROOT).as_posix()
    reset, docker, calls = _prepare(
        portable_tmp_path,
        (
            "#!/usr/bin/env bash\n"
            f"printf '%s\\n' \"$*\" >> \"{calls_relative}\"\n"
            "[[ \"${1:-}\" == \"info\" ]] && exit 0\n"
            "[[ \"$*\" == *\"config --format json\"* ]] && "
            "printf '{\"name\":\"docpilot-infrastructure\"}' && exit 0\n"
            "[[ \"$*\" == *\"config --services\"* ]] && "
            "printf 'minio\\nminio-init\\npostgres\\nredis\\n' && exit 0\n"
            "[[ \"$*\" == *\"down --volumes --remove-orphans\"* ]] && exit 0\n"
            "exit 31\n"
        ).encode("utf-8"),
    )

    result = _run(reset, docker, "--yes")

    call_text = calls.read_text(encoding="utf-8")
    assert result.returncode == 0
    assert "config --format json" in call_text
    assert "config --services" in call_text
    assert "down --volumes --remove-orphans" in call_text
