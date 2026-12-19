"""Worker 运维脚本的进程身份与环境优先级测试。"""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_worker_start_preserves_explicit_redis_url() -> None:
    script = (ROOT / "scripts/backend/worker/start.sh").read_text(encoding="utf-8")
    assert 'if [[ -z "${REDIS_URL:-}" ]]' in script


def test_worker_check_verifies_command_file_and_process_arguments() -> None:
    script = (ROOT / "scripts/backend/worker/check.sh").read_text(encoding="utf-8")
    assert "COMMAND_FILE=" in script
    assert "PROCESS_ARGS=" in script
    assert '"app.modules.tasks.worker"' in script
    assert 'rm -f "$PID_FILE" "$COMMAND_FILE"' in script
