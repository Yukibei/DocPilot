"""LLM 请求消息与工具描述的结构化类型。"""
from __future__ import annotations

from typing import Literal, TypeAlias, TypedDict

JsonPrimitive: TypeAlias = str | int | float | bool | None
JsonValue: TypeAlias = JsonPrimitive | list["JsonValue"] | dict[str, "JsonValue"]
JsonObject: TypeAlias = dict[str, JsonValue]


class LLMFunctionCall(TypedDict):
    name: str
    arguments: str


class LLMToolCall(TypedDict):
    id: str
    type: Literal["function"]
    function: LLMFunctionCall


class LLMMessage(TypedDict, total=False):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None
    tool_calls: list[LLMToolCall]
    tool_call_id: str


LLMTool: TypeAlias = JsonObject
