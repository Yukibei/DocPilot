"""应用生命周期编排骨架。"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI

ApplicationHook = Callable[[FastAPI], Awaitable[None]]
Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LifespanHooks:
    """后续基础设施任务可注入的启动与关闭钩子。"""

    startup: tuple[ApplicationHook, ...] = ()
    shutdown: tuple[ApplicationHook, ...] = ()


def _hook_name(hook: ApplicationHook) -> str:
    return getattr(hook, "__name__", hook.__class__.__name__)


async def _run_shutdown_hooks(
    app: FastAPI,
    hooks: tuple[ApplicationHook, ...],
    count: int,
) -> list[BaseException]:
    errors: list[BaseException] = []
    for index in range(min(count, len(hooks)) - 1, -1, -1):
        hook = hooks[index]
        try:
            await hook(app)
            _LOG.info("关闭钩子完成 [%d]: %s", index, _hook_name(hook))
        except BaseException as exc:
            errors.append(exc)
            _LOG.exception("关闭钩子失败 [%d]: %s", index, _hook_name(hook))
    return errors


def _raise_shutdown_errors(errors: list[BaseException]) -> None:
    if len(errors) == 1:
        raise errors[0]
    if errors:
        raise BaseExceptionGroup("多个应用关闭钩子失败", errors)


def build_lifespan(hooks: LifespanHooks | None = None) -> Lifespan:
    """创建无导入副作用的 lifespan。"""
    active_hooks = hooks or LifespanHooks()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        from app.services.store import store
        from app.services.execution.jobs import execution_jobs
        from app.services.agent_runs import agent_runs

        store.initialize()
        execution_jobs.initialize(store)
        agent_runs.initialize(store)
        completed_startups = 0
        try:
            for index, hook in enumerate(active_hooks.startup):
                await hook(app)
                completed_startups += 1
                _LOG.info("启动钩子完成 [%d]: %s", index, _hook_name(hook))
        except BaseException as startup_error:
            cleanup_errors = await _run_shutdown_hooks(
                app,
                active_hooks.shutdown,
                completed_startups,
            )
            if cleanup_errors:
                raise BaseExceptionGroup(
                    "应用启动失败且补偿清理失败",
                    [startup_error, *cleanup_errors],
                ) from startup_error
            raise

        try:
            yield
        except BaseException as runtime_error:
            shutdown_errors = await _run_shutdown_hooks(
                app,
                active_hooks.shutdown,
                len(active_hooks.shutdown),
            )
            if shutdown_errors:
                raise BaseExceptionGroup(
                    "应用运行与关闭均失败",
                    [runtime_error, *shutdown_errors],
                ) from runtime_error
            raise
        else:
            shutdown_errors = await _run_shutdown_hooks(
                app,
                active_hooks.shutdown,
                len(active_hooks.shutdown),
            )
            _raise_shutdown_errors(shutdown_errors)

    return lifespan


enterprise_lifespan = build_lifespan()

__all__ = ["LifespanHooks", "build_lifespan", "enterprise_lifespan"]
