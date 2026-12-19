"""Worker 运维脚本的进程生命周期契约。"""
from __future__ import annotations

import os
from pathlib import Path

from conftest import (
    PROJECT_ROOT,
    copy_script,
    prepare_worker_stop,
    run_scenario,
    run_script,
)


def test_worker_start_cleans_pid_when_process_exits_early(
    portable_tmp_path: Path,
) -> None:
    script = copy_script("scripts/backend/worker/start.sh", portable_tmp_path)
    worker_module = portable_tmp_path / "backend/app/modules/tasks/worker.py"
    worker_module.parent.mkdir(parents=True)
    worker_module.touch()
    fake_bin = portable_tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake_uv = fake_bin / "uv"
    fake_uv.write_bytes(b"#!/usr/bin/env bash\nexit 7\n")
    fake_uv.chmod(0o755)
    env = os.environ.copy()
    env["UV_BIN"] = fake_uv.relative_to(PROJECT_ROOT).as_posix()

    result = run_script(script, env=env)

    assert result.returncode != 0
    assert "启动后异常退出" in result.stdout + result.stderr
    assert not (portable_tmp_path / "logs/backend-worker.pid").exists()
    assert not (portable_tmp_path / "logs/backend-worker.command").exists()


def test_worker_stop_cleans_stale_pid(portable_tmp_path: Path) -> None:
    stop_script, log_dir = prepare_worker_stop(portable_tmp_path)
    (log_dir / "backend-worker.pid").write_text("999999", encoding="utf-8")
    (log_dir / "backend-worker.command").write_text(
        "app.modules.tasks.worker", encoding="utf-8"
    )
    script_path = stop_script.relative_to(PROJECT_ROOT).as_posix()

    result = run_scenario(portable_tmp_path, f'bash "{script_path}"\n')

    assert result.returncode != 0
    assert "已清理过期进程记录" in result.stdout + result.stderr
    assert not (log_dir / "backend-worker.pid").exists()
    assert not (log_dir / "backend-worker.command").exists()


def test_worker_stop_rejects_reused_pid(portable_tmp_path: Path) -> None:
    stop_script, log_dir = prepare_worker_stop(portable_tmp_path)
    script_path = stop_script.relative_to(PROJECT_ROOT).as_posix()
    pid_file = (log_dir / "backend-worker.pid").relative_to(PROJECT_ROOT).as_posix()
    command_file = (log_dir / "backend-worker.command").relative_to(PROJECT_ROOT).as_posix()
    scenario = f"""#!/usr/bin/env bash
set -u
bash -c 'exec -a unrelated-process sleep 30' &
OTHER_PID=$!
echo "$OTHER_PID" > "{pid_file}"
echo "app.modules.tasks.worker" > "{command_file}"
bash "{script_path}"
STATUS=$?
if kill -0 "$OTHER_PID" 2>/dev/null; then
  echo "process-alive=1"
  kill -KILL "$OTHER_PID"
  wait "$OTHER_PID" 2>/dev/null || true
else
  echo "process-alive=0"
fi
exit "$STATUS"
"""

    result = run_scenario(portable_tmp_path, scenario)

    assert result.returncode != 0
    assert "进程身份不匹配" in result.stdout + result.stderr
    assert "process-alive=1" in result.stdout
    assert not (log_dir / "backend-worker.pid").exists()
    assert not (log_dir / "backend-worker.command").exists()


def test_worker_stop_waits_for_normal_exit(portable_tmp_path: Path) -> None:
    stop_script, log_dir = prepare_worker_stop(portable_tmp_path)
    script_path = stop_script.relative_to(PROJECT_ROOT).as_posix()
    pid_file = (log_dir / "backend-worker.pid").relative_to(PROJECT_ROOT).as_posix()
    command_file = (log_dir / "backend-worker.command").relative_to(PROJECT_ROOT).as_posix()
    scenario = f"""#!/usr/bin/env bash
set -u
bash -c 'exec -a app.modules.tasks.worker sleep 30' &
WORKER_PID=$!
echo "$WORKER_PID" > "{pid_file}"
echo "app.modules.tasks.worker" > "{command_file}"
bash "{script_path}"
STATUS=$?
if kill -0 "$WORKER_PID" 2>/dev/null; then echo "process-alive=1"; else echo "process-alive=0"; fi
exit "$STATUS"
"""

    result = run_scenario(portable_tmp_path, scenario)

    assert result.returncode == 0
    assert "Worker 已停止" in result.stdout + result.stderr
    assert "process-alive=0" in result.stdout
    assert not (log_dir / "backend-worker.pid").exists()
    assert not (log_dir / "backend-worker.command").exists()


def test_worker_stop_times_out_without_deleting_pid(portable_tmp_path: Path) -> None:
    stop_script, log_dir = prepare_worker_stop(portable_tmp_path)
    script_path = stop_script.relative_to(PROJECT_ROOT).as_posix()
    pid_file = (log_dir / "backend-worker.pid").relative_to(PROJECT_ROOT).as_posix()
    command_file = (log_dir / "backend-worker.command").relative_to(PROJECT_ROOT).as_posix()
    scenario = f"""#!/usr/bin/env bash
set -u
bash -c 'trap "" TERM; exec -a app.modules.tasks.worker sleep 30' &
WORKER_PID=$!
echo "$WORKER_PID" > "{pid_file}"
echo "app.modules.tasks.worker" > "{command_file}"
bash "{script_path}"
STATUS=$?
if [[ -f "{pid_file}" ]]; then echo "pid-exists=1"; else echo "pid-exists=0"; fi
kill -KILL "$WORKER_PID" 2>/dev/null || true
wait "$WORKER_PID" 2>/dev/null || true
exit "$STATUS"
"""

    result = run_scenario(portable_tmp_path, scenario)

    assert result.returncode != 0
    assert "停止超时" in result.stdout + result.stderr
    assert "pid-exists=1" in result.stdout
