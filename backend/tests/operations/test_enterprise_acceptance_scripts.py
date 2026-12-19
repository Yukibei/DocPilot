"""第一批企业平台统一验收脚本契约。"""
from __future__ import annotations

from pathlib import Path

from conftest import PROJECT_ROOT, ScriptSandbox


EXPECTED_ACCEPTANCE_CALLS = [
    "scripts/infra/health.sh",
    "scripts/backend/db/check.sh",
    "scripts/backend/check.sh --test backend/tests/core backend/tests/test_logging_config.py",
    "scripts/backend/check.sh --integration backend/tests/integration",
    "scripts/backend/check.sh --architecture",
    "scripts/frontend/check.sh",
    "scripts/frontend/check.sh --architecture",
    "scripts/frontend/auth-shell.sh",
    "scripts/frontend/enterprise/space-switching.sh",
    "scripts/frontend/enterprise/dashboard-shell.sh",
    "scripts/frontend/enterprise/operations-pages.sh",
    "scripts/frontend/legacy-editor-route.sh",
    "scripts/frontend/layout/chat-input-layout.sh",
    "scripts/frontend/layout/left-panel-layout.sh",
    "scripts/frontend/layout/preview-toolbar-layout.sh",
    "scripts/quality/sensitive-log-scan.sh",
]


def test_enterprise_acceptance_runs_required_scripts_in_order(
    script_sandbox: ScriptSandbox,
) -> None:
    result = script_sandbox.run_acceptance()

    assert result.returncode == 0, result.output
    assert script_sandbox.calls == EXPECTED_ACCEPTANCE_CALLS
    assert script_sandbox.acceptance_log.is_file()


def test_enterprise_acceptance_stops_after_first_failure(
    script_sandbox: ScriptSandbox,
) -> None:
    script_sandbox.fail_on("scripts/backend/db/check.sh")

    result = script_sandbox.run_acceptance()

    assert result.returncode == 19
    assert script_sandbox.calls == EXPECTED_ACCEPTANCE_CALLS[:2]
    assert "验收失败" in result.output
    assert script_sandbox.acceptance_log.is_file()


def test_architecture_gate_rejects_oversized_dynamic_file(
    script_sandbox: ScriptSandbox,
) -> None:
    script_sandbox.write_source("backend/app/modules/too_large.py", "line\n" * 301)

    result = script_sandbox.run_quality("architecture.sh", "backend")

    assert result.returncode != 0
    assert "超过 300 行" in result.output


def test_architecture_gate_rejects_dense_source_directory(
    script_sandbox: ScriptSandbox,
) -> None:
    for index in range(9):
        script_sandbox.write_source(
            f"frontend/src/features/spaces/file_{index}.ts", "export {};\n"
        )

    result = script_sandbox.run_quality("architecture.sh", "frontend")

    assert result.returncode != 0
    assert "直属源文件超过 8 个" in result.output


def test_architecture_gate_does_not_block_on_alembic_history_density(
    script_sandbox: ScriptSandbox,
) -> None:
    for index in range(9):
        script_sandbox.write_source(
            f"backend/migrations/versions/revision_{index}.py", "revision = 'x'\n"
        )

    result = script_sandbox.run_quality("architecture.sh", "backend")

    assert result.returncode == 0, result.output


def test_architecture_gate_scopes_out_legacy_editor_services(
    script_sandbox: ScriptSandbox,
) -> None:
    script_sandbox.write_source(
        "backend/app/services/legacy_large.py", "legacy_line\n" * 301
    )

    result = script_sandbox.run_quality("architecture.sh", "backend")

    assert result.returncode == 0, result.output


def test_sensitive_scan_rejects_secret_without_echoing_value(
    script_sandbox: ScriptSandbox,
) -> None:
    secret = "sk-live-example-sensitive-value"
    script_sandbox.write_log("bad.log", f"OPENAI_API_KEY={secret}\n")

    result = script_sandbox.run_quality("sensitive-log-scan.sh")

    assert result.returncode != 0
    assert "bad.log:1" in result.output
    assert secret not in result.output


def test_sensitive_scan_accepts_documented_placeholder(
    script_sandbox: ScriptSandbox,
) -> None:
    script_sandbox.write_log("placeholder.log", "OPENAI_API_KEY=<请配置>\n")

    result = script_sandbox.run_quality("sensitive-log-scan.sh")

    assert result.returncode == 0, result.output


def test_sensitive_scan_ignores_archived_red_test_evidence(
    script_sandbox: ScriptSandbox,
) -> None:
    script_sandbox.write_log(
        "task-example-red.log", "OPENAI_API_KEY=sk-test-evidence-only-value\n"
    )

    result = script_sandbox.run_quality("sensitive-log-scan.sh")

    assert result.returncode == 0, result.output


def test_check_scripts_expose_architecture_mode() -> None:
    backend = _read("scripts/backend/check.sh")
    frontend = _read("scripts/frontend/check.sh")

    assert '"${1:-}" == "--architecture"' in backend
    assert "scripts/quality/architecture.sh\" backend" in backend
    assert '"${1:-}" == "--architecture"' in frontend
    assert "scripts/quality/architecture.sh\" frontend" in frontend


def _read(relative_path: str) -> str:
    return (Path(PROJECT_ROOT) / relative_path).read_text(encoding="utf-8")
