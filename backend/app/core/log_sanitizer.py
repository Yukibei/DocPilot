"""历史日志的一次性规范化与脱敏工具。"""
from __future__ import annotations

import argparse
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.core.logging import redact


_LOG_SUFFIXES = frozenset({".log", ".json", ".md", ".txt"})
_OPENAI_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}")
_CONNECTION_CREDENTIAL = re.compile(
    r"(?i)(?P<prefix>\b(?:postgresql|postgres|redis)://[^:/\s]+:)"
    r"(?P<password>[^@/\s]+)(?P<suffix>@)"
)


@dataclass(frozen=True, slots=True)
class SanitizationReport:
    scanned_files: int
    changed_files: int


def _sanitize_text(content: str) -> str:
    sanitized = redact(content)
    sanitized = _OPENAI_KEY.sub("sk-***", sanitized)
    return _CONNECTION_CREDENTIAL.sub(
        lambda match: f"{match.group('prefix')}***{match.group('suffix')}",
        sanitized,
    )


def sanitize_log_file(path: Path) -> bool:
    original = path.read_bytes()
    normalized = original.replace(b"\x00", b"").decode("utf-8", errors="replace")
    sanitized = _sanitize_text(normalized)
    encoded = sanitized.encode("utf-8")
    if encoded == original:
        return False

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".redacting", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return True


def sanitize_log_directory(log_dir: Path) -> SanitizationReport:
    if not log_dir.is_dir():
        return SanitizationReport(scanned_files=0, changed_files=0)
    files = tuple(
        path
        for path in sorted(log_dir.rglob("*"))
        if path.is_file() and path.suffix.lower() in _LOG_SUFFIXES
    )
    changed = sum(1 for path in files if sanitize_log_file(path))
    return SanitizationReport(scanned_files=len(files), changed_files=changed)


def main() -> None:
    parser = argparse.ArgumentParser(description="规范化并脱敏历史日志")
    parser.add_argument("log_dir", type=Path)
    arguments = parser.parse_args()
    report = sanitize_log_directory(arguments.log_dir)
    print(
        f"历史日志脱敏完成：扫描 {report.scanned_files} 个文件，"
        f"更新 {report.changed_files} 个文件。"
    )


if __name__ == "__main__":
    main()
