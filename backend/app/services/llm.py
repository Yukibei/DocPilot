"""OpenAI 兼容 LLM 客户端封装（中转可配，后期换 DeepSeek/通义只改 .env）。"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

from openai import OpenAI

from app.config import settings
from app.models.llm import JsonObject, LLMMessage, LLMTool


class LLMError(RuntimeError):
    pass


_LOG = logging.getLogger(__name__)
_RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}
MODEL_SERVICE_UNAVAILABLE = "模型服务暂时不可用，请稍后重试。当前文档和任务记录已保留。"


@dataclass
class CircuitBreaker:
    failures: int = 0
    opened_until: float = 0.0

    def is_open(self) -> bool:
        return time.time() < self.opened_until

    def record_success(self) -> None:
        self.failures = 0
        self.opened_until = 0.0

    def record_failure(self) -> None:
        self.failures += 1
        threshold = max(settings.llm_circuit_failure_threshold, 1)
        if self.failures >= threshold:
            self.opened_until = time.time() + settings.llm_circuit_cooldown_seconds


_circuit_state: dict[str, CircuitBreaker] = {}


def _client() -> OpenAI:
    if not settings.openai_api_key:
        raise LLMError("未配置 OPENAI_API_KEY，请在 backend/.env 中填写")
    return OpenAI(
        base_url=settings.openai_base_url,
        api_key=settings.openai_api_key,
        timeout=settings.llm_timeout,
        max_retries=0,
    )


def reset_circuit_state() -> None:
    _circuit_state.clear()


def model_chain(primary: str | None) -> list[str]:
    return _unique_models([primary, settings.openai_model, settings.fast_model])


def chat_stream(
    messages: list[LLMMessage],
    tools: list[LLMTool] | None = None,
    temperature: float = 0.2,
):
    """流式对话，直接透传 openai chunk 迭代器。"""
    kwargs: dict[str, object] = dict(
        messages=messages,
        temperature=temperature,
        stream=True,
    )
    if tools:
        kwargs["tools"] = tools
    return _create_chat_completion(model_chain(settings.plan_model), kwargs)


def chat_json(
    messages: list[LLMMessage],
    temperature: float = 0.1,
    model: str | None = None,
) -> JsonObject:
    """非流式 JSON 模式，用于润色等结构化子任务。"""
    resp = _create_chat_completion(
        model_chain(model or settings.openai_model),
        {
            "messages": messages,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        },
    )
    content = resp.choices[0].message.content or "{}"
    try:
        data = json.loads(content)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM 返回非法 JSON: {content[:200]}") from exc


def _create_chat_completion(models: list[str], kwargs: dict[str, object]):
    client = _client()
    errors: list[str] = []
    last_error: Exception | None = None
    for model in models:
        breaker = _circuit_state.setdefault(model, CircuitBreaker())
        if breaker.is_open():
            errors.append(f"{model}: 熔断中")
            continue
        for attempt in range(max(settings.llm_max_retries, 0) + 1):
            try:
                resp = client.chat.completions.create(model=model, **kwargs)
                breaker.record_success()
                return resp
            except Exception as exc:
                last_error = exc
                retryable = _is_retryable(exc)
                _LOG.exception(
                    "模型调用失败 model=%s attempt=%s retryable=%s",
                    model,
                    attempt + 1,
                    retryable,
                )
                if not retryable:
                    breaker.record_failure()
                    raise LLMError(_public_error(exc)) from exc
                breaker.record_failure()
                errors.append(f"{model}: {type(exc).__name__}")
                if attempt < settings.llm_max_retries:
                    _sleep_before_retry(exc, attempt)
        _LOG.warning("模型 %s 多次失败，尝试 fallback", model)
    _LOG.error("模型链全部不可用: %s", "；".join(errors[-6:]))
    raise LLMError(_public_error(last_error) if last_error else MODEL_SERVICE_UNAVAILABLE)


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status in _RETRYABLE_STATUS:
        return True
    name = type(exc).__name__.lower()
    return any(key in name for key in ("timeout", "ratelimit", "server", "connection"))


def _sleep_before_retry(exc: Exception, attempt: int) -> None:
    backoff = max(settings.llm_retry_backoff_seconds, 0.0)
    delay = max(backoff * (attempt + 1), _retry_after(exc))
    if delay:
        time.sleep(min(delay, 60.0))


def _retry_after(exc: Exception) -> float:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        value = body.get("retry_after")
        if isinstance(value, (int, float)):
            return max(float(value), 0.0)
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        value = headers.get("retry-after")
        try:
            return max(float(value), 0.0) if value is not None else 0.0
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def _public_error(exc: Exception | None) -> str:
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        return "模型服务鉴权失败，请检查 API Key 和中转分组权限。任务记录已保留。"
    if status == 404:
        return "中转服务找不到当前模型，请检查模型名称或分组映射。任务记录已保留。"
    if status == 429:
        return "模型服务正在限流，请稍后重试。任务记录已保留。"
    if status in (502, 503, 504):
        return "模型中转网关暂时不可用（上游返回 5xx），请稍后重试或切换分组。任务记录已保留。"
    return MODEL_SERVICE_UNAVAILABLE


def _unique_models(models: list[str | None]) -> list[str]:
    result: list[str] = []
    for model in models:
        if model and model not in result:
            result.append(model)
    return result


def polish_texts(texts: list[str], instruction: str) -> list[str]:
    """逐段润色：输入 N 段，返回 N 段（1:1 对应，保证格式回填安全）。

    空段与纯空白段原样保留，不送 LLM。
    """
    idx_map = [i for i, t in enumerate(texts) if t.strip()]
    if not idx_map:
        return texts

    payload = [texts[i] for i in idx_map]
    messages = [
        {
            "role": "system",
            "content": (
                "你是专业中文公文/技术文档润色助手。对输入的每个段落按要求改写，"
                "必须返回 JSON 对象 {\"texts\": [...]}，数组长度与输入完全一致，"
                "逐段一一对应。禁止合并/拆分段落，禁止添加编号或解释。"
                "段落中的专有名词、数字、型号必须原样保留。"
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {"instruction": instruction, "paragraphs": payload}, ensure_ascii=False
            ),
        },
    ]

    for attempt in range(2):
        data = chat_json(messages, model=settings.polish_model)
        out = data.get("texts")
        if isinstance(out, list) and len(out) == len(payload) and all(
            isinstance(t, str) for t in out
        ):
            result = list(texts)
            for pos, new_text in zip(idx_map, out):
                result[pos] = new_text
            return result
        messages.append(
            {
                "role": "user",
                "content": f"返回数组长度({len(out) if isinstance(out, list) else '非数组'})"
                f"与输入({len(payload)})不一致，请重新输出，长度必须一致。",
            }
        )
    raise LLMError("润色失败：模型多次返回与输入段数不一致的结果")
