"""EditPlan 执行引擎对外入口。

内部实现拆分在 `app.services.execution`，这里保留兼容导出，避免路由与测试
直接依赖内部模块。
"""
from __future__ import annotations

from app.services.execution.errors import ExecuteError
from app.services.execution.runner import (
    ExecuteResult,
    execute_plan,
    rollback_to_checkpoint,
)

__all__ = ["ExecuteError", "ExecuteResult", "execute_plan", "rollback_to_checkpoint"]
