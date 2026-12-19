"""统一日志路径、格式与敏感信息脱敏。"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Literal

LogService = Literal["api", "worker", "migration", "infrastructure"]

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_SECRET_FIELDS = (
    "password|api_key|openai_api_key|cookie|authorization|"
    "token|access_token|refresh_token"
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[^\s,;]+")
_QUOTED_SECRET_PATTERN = re.compile(
    rf"(?i)(?P<key>[\"'](?:{_SECRET_FIELDS})[\"'])"
    r"(?P<separator>\s*[:=]\s*)(?P<quote>[\"'])(?P<value>.*?)(?P=quote)"
)
_SECRET_PATTERN = re.compile(
    rf"(?i)(?P<key>\b(?:password|api_key|openai_api_key|cookie|token|"
    rf"access_token|refresh_token)\b)(?P<separator>\s*[:=]\s*)"
    r"(?P<value>\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_AUTHORIZATION_PATTERN = re.compile(
    r"(?i)(?P<key>\bauthorization\b)(?P<separator>\s*[:=]\s*)"
    r"(?P<value>[^\r\n,;]+)"
)


@dataclass(frozen=True, slots=True)
class LoggingSettings:
    """各进程日志文件的强类型配置。"""

    log_dir: Path
    api_log: Path
    worker_log: Path
    migration_log: Path
    infrastructure_log: Path
    max_bytes: int = 5 * 1024 * 1024
    backup_count: int = 3

    @classmethod
    def for_project(cls) -> "LoggingSettings":
        return cls.from_log_dir(_PROJECT_ROOT / "logs")

    @classmethod
    def from_log_dir(cls, log_dir: Path) -> "LoggingSettings":
        resolved_dir = log_dir.resolve()
        return cls(
            log_dir=resolved_dir,
            api_log=resolved_dir / "backend-api.log",
            worker_log=resolved_dir / "backend-worker.log",
            migration_log=resolved_dir / "backend-migration.log",
            infrastructure_log=resolved_dir / "infra.log",
        )

    def path_for(self, service: LogService) -> Path:
        paths: dict[LogService, Path] = {
            "api": self.api_log,
            "worker": self.worker_log,
            "migration": self.migration_log,
            "infrastructure": self.infrastructure_log,
        }
        return paths[service]


def redact(message: str) -> str:
    """清除日志文本中的常见令牌和凭据。"""

    redacted = _BEARER_PATTERN.sub("Bearer ***", message)
    redacted = _QUOTED_SECRET_PATTERN.sub(
        lambda match: (
            f"{match.group('key')}{match.group('separator')}"
            f"{match.group('quote')}***{match.group('quote')}"
        ),
        redacted,
    )
    redacted = _SECRET_PATTERN.sub(
        lambda match: f"{match.group('key')}{match.group('separator')}***",
        redacted,
    )
    return _AUTHORIZATION_PATTERN.sub(
        lambda match: f"{match.group('key')}{match.group('separator')}***",
        redacted,
    )


class RedactingFormatter(logging.Formatter):
    """对完整格式化结果脱敏，包括异常与堆栈文本。"""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


class SecretRedactionFilter(logging.Filter):
    """原地清理 LogRecord，确保记录流向任何宿主 handler 前均已脱敏。"""

    _docpilot_redaction = True

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        if record.exc_info:
            formatter = logging.Formatter()
            record.exc_text = redact(formatter.formatException(record.exc_info))
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def _ensure_redaction_filter(handler: logging.Handler) -> None:
    if any(
        getattr(active_filter, "_docpilot_redaction", False)
        for active_filter in handler.filters
    ):
        return
    handler.addFilter(SecretRedactionFilter())


def configure_logging(
    service: LogService,
    *,
    settings: LoggingSettings | None = None,
    level: int = logging.INFO,
) -> logging.Logger:
    """配置根日志器，同时输出到项目日志文件和控制台。"""

    active_settings = settings or LoggingSettings.for_project()
    active_settings.log_dir.mkdir(parents=True, exist_ok=True)

    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        _ensure_redaction_filter(handler)
        if getattr(handler, "_docpilot_managed", False):
            root_logger.removeHandler(handler)
            handler.close()

    formatter = RedactingFormatter(
        "%(asctime)s %(levelname)s [%(name)s] %(message)s"
    )

    file_handler = RotatingFileHandler(
        active_settings.path_for(service),
        maxBytes=active_settings.max_bytes,
        backupCount=active_settings.backup_count,
        encoding="utf-8",
    )
    stream_handler = logging.StreamHandler()
    for handler in (file_handler, stream_handler):
        setattr(handler, "_docpilot_managed", True)
        _ensure_redaction_filter(handler)
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)

    root_logger.setLevel(level)
    return root_logger
