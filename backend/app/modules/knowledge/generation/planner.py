"""任务规划智能体：把用户的编写需求拆成可检索、可逐节编写的计划。"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.services.llm import chat_json


SYSTEM_PROMPT = """你是投标文件编写的任务规划助手。

用户会给出一个文档编写需求。你要把它拆解成若干章节，并为每个章节给出用于检索知识库的查询词。

规则：
1. 章节数量控制在 2 到 6 个，标题使用中文，贴合投标文件的表述习惯。
2. 每个章节给出 2 到 4 条检索查询词，查询词要具体到工艺、材料、指标或措施，不要用空泛的词。
3. 只做规划，不要编写正文内容。
4. 必须返回 JSON 对象：
{"title":"文档标题","sections":[{"heading":"章节标题","queries":["查询词1","查询词2"]}]}
"""


class SectionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    heading: str = Field(min_length=1)
    queries: tuple[str, ...] = Field(min_length=1)


class WritingPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1)
    sections: tuple[SectionPlan, ...] = Field(min_length=1)


def plan_document(requirement: str) -> WritingPlan:
    data = chat_json(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": requirement},
        ],
        model=settings.plan_model,
    )
    return WritingPlan.model_validate(data)
