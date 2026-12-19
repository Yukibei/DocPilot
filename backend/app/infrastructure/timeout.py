"""基础设施探针共用的超时校验。"""
from __future__ import annotations

import math


def require_positive_timeout(value: float) -> float:
    """返回有限正超时，否则快速拒绝配置。"""

    if not math.isfinite(value) or value <= 0:
        raise ValueError("timeout_seconds 必须是有限正数")
    return value
