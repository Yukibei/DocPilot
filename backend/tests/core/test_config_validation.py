from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("port", 0),
        ("port", 65536),
        ("llm_timeout", 0),
        ("llm_timeout", math.nan),
        ("llm_timeout", math.inf),
        ("llm_max_retries", -1),
        ("llm_retry_backoff_seconds", -0.1),
        ("llm_retry_backoff_seconds", math.nan),
        ("llm_circuit_failure_threshold", 0),
        ("llm_circuit_cooldown_seconds", 0),
        ("llm_circuit_cooldown_seconds", math.nan),
        ("plan_max_retries", -1),
        ("tool_loop_max_steps", 0),
        ("session_ttl_hours", -1),
        ("session_ttl_hours", math.nan),
        ("session_ttl_hours", math.inf),
        ("database_url", ""),
        ("redis_url", ""),
        ("workspace_dir", ""),
        ("storage_backend", "unknown"),
        ("storage_bucket", ""),
        ("docpilot_api_key", "x" * 4097),
    ],
)
def test_invalid_settings_fail_fast(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_boundary_values_remain_compatible() -> None:
    configured = Settings(
        _env_file=None,
        port=1,
        llm_timeout=0.01,
        llm_max_retries=0,
        llm_retry_backoff_seconds=0,
        plan_max_retries=0,
        tool_loop_max_steps=1,
        session_ttl_hours=0,
    )

    assert configured.port == 1
    assert configured.llm_max_retries == 0
    assert configured.plan_max_retries == 0
    assert configured.session_ttl_hours == 0
