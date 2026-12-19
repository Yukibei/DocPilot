"""运维脚本测试的可移植沙箱。"""
from __future__ import annotations

import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def portable_tmp_path() -> Iterator[Path]:
    base = PROJECT_ROOT / "logs/test-tmp"
    base.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="operational-", dir=base))
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)
        try:
            base.rmdir()
        except OSError:
            pass


def copy_script(relative_path: str, temporary_root: Path) -> Path:
    source = PROJECT_ROOT / relative_path
    target = temporary_root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    if relative_path.startswith("scripts/backend/db/"):
        shutil.copy2(
            PROJECT_ROOT / "scripts/backend/db/common.sh",
            target.parent / "common.sh",
        )
    return target


def run_script(
    script: Path,
    *,
    env: dict[str, str],
    arguments: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str]:
    script_path = script.relative_to(PROJECT_ROOT).as_posix()
    uv_path = Path(env["UV_BIN"])
    command = (
        f'UV_BIN="$(cd {shlex.quote(uv_path.parent.as_posix())} && pwd)/'
        f'{shlex.quote(uv_path.name)}"; export UV_BIN; '
        f"bash {shlex.quote(script_path)} "
        f"{' '.join(shlex.quote(argument) for argument in arguments)}"
    )
    return subprocess.run(
        ["bash", "-c", command],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def prepare_worker_stop(temporary_root: Path) -> tuple[Path, Path]:
    stop_script = copy_script("scripts/backend/worker/stop.sh", temporary_root)
    worker_module = temporary_root / "backend/app/modules/tasks/worker.py"
    worker_module.parent.mkdir(parents=True)
    worker_module.touch()
    (temporary_root / "logs").mkdir()
    return stop_script, temporary_root / "logs"


def run_scenario(temporary_root: Path, content: str) -> subprocess.CompletedProcess[str]:
    scenario = temporary_root / "scenario.sh"
    scenario.write_bytes(content.encode("utf-8"))
    scenario.chmod(0o755)
    return subprocess.run(
        ["bash", scenario.relative_to(PROJECT_ROOT).as_posix()],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


@dataclass(frozen=True, slots=True)
class ScriptResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def output(self) -> str:
        return self.stdout + self.stderr


@dataclass(slots=True)
class ScriptSandbox:
    root: Path
    _failed_command: str = ""

    @property
    def acceptance_log(self) -> Path:
        return self.root / "logs/enterprise-acceptance.log"

    @property
    def calls(self) -> list[str]:
        path = self.root / "logs/fake-bash-calls.log"
        if not path.is_file():
            return []
        calls: list[str] = []
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            normalized = raw_line.replace("\\", "/")
            marker = normalized.find("scripts/")
            calls.append(normalized[marker:] if marker >= 0 else normalized)
        return calls

    def fail_on(self, command: str) -> None:
        self._failed_command = command

    def write_source(self, relative_path: str, content: str) -> Path:
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def write_log(self, name: str, content: str) -> Path:
        return self.write_source(f"logs/{name}", content)

    def run_acceptance(self) -> ScriptResult:
        script = self._copy("scripts/dev/enterprise-acceptance.sh")
        fake_bin = self.root / "fake-bin"
        fake_bin.mkdir(parents=True, exist_ok=True)
        fake_bash = fake_bin / "bash"
        fake_bash.write_text(
            "#!/bin/bash\n"
            "printf '%s\\n' \"$*\" >> \"$FAKE_BASH_CALLS\"\n"
            "if [[ -n \"${FAKE_BASH_FAIL:-}\" && \"$*\" == *\"$FAKE_BASH_FAIL\"* ]]; then\n"
            "  exit 19\n"
            "fi\n"
            "exit 0\n",
            encoding="utf-8",
            newline="\n",
        )
        fake_bash.chmod(0o755)
        fake_bin_path = fake_bin.relative_to(PROJECT_ROOT).as_posix()
        calls_path = (self.root / "logs/fake-bash-calls.log").relative_to(
            PROJECT_ROOT
        ).as_posix()
        assignments = (
            f'PATH="$(pwd)/{fake_bin_path}:$PATH"',
            f'FAKE_BASH_CALLS="$(pwd)/{calls_path}"',
            f"FAKE_BASH_FAIL={shlex.quote(self._failed_command)}",
        )
        return self._run(script, assignments=assignments)

    def run_quality(self, name: str, *arguments: str) -> ScriptResult:
        script = self._copy(f"scripts/quality/{name}")
        return self._run(script, arguments=arguments)

    def _copy(self, relative_path: str) -> Path:
        source = PROJECT_ROOT / relative_path
        assert source.is_file(), f"缺少脚本：{relative_path}"
        target = self.root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return target

    def _run(
        self,
        script: Path,
        *,
        arguments: tuple[str, ...] = (),
        assignments: tuple[str, ...] = (),
    ) -> ScriptResult:
        script_path = script.relative_to(PROJECT_ROOT).as_posix()
        command = " ".join(
            [
                *assignments,
                "/bin/bash",
                shlex.quote(script_path),
                *(shlex.quote(argument) for argument in arguments),
            ]
        )
        completed = subprocess.run(
            ["bash", "-c", command],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return ScriptResult(completed.returncode, completed.stdout, completed.stderr)


@pytest.fixture
def script_sandbox() -> Iterator[ScriptSandbox]:
    base = PROJECT_ROOT / "logs/test-tmp"
    base.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="acceptance-", dir=base))
    (root / "logs").mkdir()
    try:
        yield ScriptSandbox(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
        try:
            base.rmdir()
        except OSError:
            pass
