from __future__ import annotations

import io
import logging
from pathlib import Path

from app.core.logging import LoggingSettings, configure_logging, redact


def test_log_paths_are_fixed_to_project_logs() -> None:
    settings = LoggingSettings.for_project()

    assert settings.log_dir == Path(__file__).resolve().parents[2] / "logs"
    assert settings.api_log.name == "backend-api.log"
    assert settings.worker_log.name == "backend-worker.log"
    assert settings.migration_log.name == "backend-migration.log"
    assert settings.infrastructure_log.name == "infra.log"
    assert all(
        path.parent == settings.log_dir
        for path in (
            settings.api_log,
            settings.worker_log,
            settings.migration_log,
            settings.infrastructure_log,
        )
    )


def test_secret_values_are_redacted() -> None:
    message = (
        "Bearer secret-token password=hunter2 api_key=sk-secret "
        "cookie=session-value authorization=Basic credentials"
    )

    redacted = redact(message)

    assert "secret-token" not in redacted
    assert "hunter2" not in redacted
    assert "sk-secret" not in redacted
    assert "session-value" not in redacted
    assert "credentials" not in redacted
    assert redacted == (
        "Bearer *** password=*** api_key=*** cookie=*** authorization=***"
    )


def test_json_and_dict_secret_values_are_redacted() -> None:
    json_message = (
        '{"password":"hunter2","api_key": "sk-secret",'
        '"cookie":"session-value","authorization":"Bearer private-token"}'
    )
    dict_message = str(
        {
            "password": "hunter2",
            "api_key": "sk-secret",
            "cookie": "session-value",
            "authorization": "Basic credentials",
        }
    )

    for message in (json_message, dict_message):
        redacted = redact(message)
        assert "hunter2" not in redacted
        assert "sk-secret" not in redacted
        assert "session-value" not in redacted
        assert "private-token" not in redacted
        assert "credentials" not in redacted
        assert "***" in redacted


def test_common_token_and_api_key_fields_are_redacted() -> None:
    message = (
        "token=plain-token access_token=access-secret "
        "refresh_token=refresh-secret openai_api_key=openai-secret "
        '{"token":"json-token","access_token":"json-access",'
        '"refresh_token":"json-refresh","openai_api_key":"json-openai"}'
    )

    redacted = redact(message)

    for secret in (
        "plain-token",
        "access-secret",
        "refresh-secret",
        "openai-secret",
        "json-token",
        "json-access",
        "json-refresh",
        "json-openai",
    ):
        assert secret not in redacted


def test_configure_logging_writes_redacted_api_log(tmp_path: Path) -> None:
    settings = LoggingSettings.from_log_dir(tmp_path)
    logger = configure_logging("api", settings=settings)

    logger.warning("authorization=Bearer private-token")
    for handler in logging.getLogger().handlers:
        handler.flush()

    content = settings.api_log.read_text(encoding="utf-8")
    assert "private-token" not in content
    assert "authorization=***" in content


def test_exception_and_stack_info_are_redacted_before_writing(tmp_path: Path) -> None:
    settings = LoggingSettings.from_log_dir(tmp_path)
    logger = configure_logging("api", settings=settings)

    try:
        raise RuntimeError("api_key=exception-secret")
    except RuntimeError:
        logger.exception("password=message-secret")

    record = logger.makeRecord(
        "stack-test",
        logging.ERROR,
        __file__,
        1,
        "cookie=record-secret",
        (),
        None,
    )
    record.stack_info = "authorization: Basic stack-secret"
    logger.handle(record)
    for handler in logger.handlers:
        handler.flush()

    content = settings.api_log.read_text(encoding="utf-8")
    for secret in (
        "exception-secret",
        "message-secret",
        "record-secret",
        "stack-secret",
    ):
        assert secret not in content


def test_configure_logging_preserves_host_handlers_without_duplicates(
    tmp_path: Path,
) -> None:
    root_logger = logging.getLogger()
    host_stream = io.StringIO()
    host_handler = logging.StreamHandler(host_stream)
    root_logger.addHandler(host_handler)

    try:
        settings = LoggingSettings.from_log_dir(tmp_path)
        configure_logging("api", settings=settings)
        configure_logging("api", settings=settings)

        assert host_handler in root_logger.handlers
        managed_handlers = [
            handler
            for handler in root_logger.handlers
            if getattr(handler, "_docpilot_managed", False)
        ]
        assert len(managed_handlers) == 2

        root_logger.warning("host-handler-still-open")
        assert "host-handler-still-open" in host_stream.getvalue()

        root_logger.warning("access_token=host-secret")
        assert "host-secret" not in host_stream.getvalue()
        assert "access_token=***" in host_stream.getvalue()
        redaction_filters = [
            active_filter
            for active_filter in host_handler.filters
            if getattr(active_filter, "_docpilot_redaction", False)
        ]
        assert len(redaction_filters) == 1
    finally:
        root_logger.removeHandler(host_handler)
        host_handler.close()
