"""历史日志脱敏工具测试。"""
from __future__ import annotations

from pathlib import Path

from app.core.log_sanitizer import sanitize_log_directory


def test_sanitize_log_directory_redacts_and_normalizes_logs(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    secret = "sk-historical-sensitive-value"
    log_file = log_dir / "backend-migration.log"
    log_file.write_bytes(
        f'password = "hunter2"\nOPENAI_API_KEY={secret}\nBearer private-token\n'
        .encode("utf-8")
        .replace(b"password", b"p\x00a\x00s\x00s\x00w\x00o\x00r\x00d\x00")
    )

    first = sanitize_log_directory(log_dir)
    second = sanitize_log_directory(log_dir)

    content = log_file.read_text(encoding="utf-8")
    assert first.scanned_files == 1
    assert first.changed_files == 1
    assert second.changed_files == 0
    assert "hunter2" not in content
    assert secret not in content
    assert "private-token" not in content
    assert "***" in content
    assert "\x00" not in content
