"""受约束编写智能体。

模型只能看到检索到的证据，且用短编号（E1、E2）而不是 64 位 chunk_id 引用证据：
让模型复写长哈希极易出错，短编号在本模块内映射回真实 chunk_id 更可靠。
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.modules.knowledge.contracts import (
    UNSUPPORTED_NOTICE,
    CitedParagraph,
    Evidence,
)
from app.services.llm import chat_json


SYSTEM_PROMPT = """你是投标文件编写助手，正在为【新项目】编写文档。必须严格遵守：

1. 只能使用下方【证据】中的内容。禁止引入证据之外的任何事实、数字、日期、人名、单位名称、项目名称、业绩或认证。
2. 每个段落必须在 evidence_ids 中列出所依据的证据编号，例如 ["E1","E3"]。
3. 段落中出现的每一个数字，都必须能在其所引证据的原文中找到。找不到就不要写这个数字。
4. 标注为【仅供方法参考】的证据来自其他项目：只能借鉴其中的施工方法、工艺流程和技术措施，
   禁止照搬其中的项目名称、工期天数、人员姓名、设备数量和业绩数据。
5. 证据不足以支撑要求的内容时，把该段落的 is_unsupported 设为 true，
   在 text 中写明还缺什么资料，绝对不要编造填充。
6. 若给出了【已完成章节】，你写的内容必须与其在术语、参数取值和技术路线上保持一致，
   不得重复叙述已写过的内容，也不得给出与之矛盾的数据。
7. 若给出了【招标要求】，你写的内容必须逐条正面响应这些要求，并在 responds_to 中
   列出该段响应的要求编号（如 ["R1","R3"]）；与招标要求无关的段落 responds_to 留空数组。
   证据不足以支撑某条要求时，为该条单独输出一个 is_unsupported 段落说明缺口，
   同样要在 responds_to 中标出它对应的要求编号，不要含糊带过。
8. 必须返回 JSON 对象：
{"paragraphs":[{"text":"段落正文","evidence_ids":["E1"],"responds_to":["R1"],"is_unsupported":false}]}
"""


class _DraftParagraph(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = Field(default="")
    evidence_ids: tuple[str, ...] = Field(default=())
    responds_to: tuple[str, ...] = Field(default=())
    is_unsupported: bool = False


class _Draft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    paragraphs: tuple[_DraftParagraph, ...] = Field(default=())


def _format_evidence(label: str, evidence: Evidence) -> str:
    usage = "可直接复用" if evidence.reusable_for_new_project else "仅供方法参考"
    return (
        f"[{label}]（{usage}）\n"
        f"章节：{' > '.join(evidence.section_path)}\n"
        f"定位：{evidence.locator}\n"
        f"原文：{evidence.normalized_text}"
    )


def write_section(
    heading: str,
    evidences: tuple[Evidence, ...],
    previous_sections: tuple[str, ...] = (),
    requirements: tuple[tuple[str, str], ...] = (),
) -> tuple[CitedParagraph, ...]:
    """requirements 为（编号, 正文）序对，编号用于回收模型标注的响应关系。"""
    if not evidences:
        return (
            CitedParagraph(
                text=f"{UNSUPPORTED_NOTICE}（章节「{heading}」未检索到任何相关证据）",
                evidence_ids=(),
                responds_to=tuple(label for label, _ in requirements),
                is_unsupported=True,
            ),
        )

    labels = {f"E{index}": evidence for index, evidence in enumerate(evidences, start=1)}
    evidence_block = "\n\n".join(
        _format_evidence(label, evidence) for label, evidence in labels.items()
    )
    context_block = (
        f"【已完成章节】\n{chr(10).join(previous_sections)}\n\n" if previous_sections else ""
    )
    requirement_labels = {label for label, _ in requirements}
    requirement_block = (
        "【招标要求】本章必须逐条响应以下要求：\n"
        + "\n".join(f"{label} {content}" for label, content in requirements)
        + "\n\n"
        if requirements
        else ""
    )
    user_content = (
        f"{context_block}{requirement_block}请编写章节：{heading}\n\n【证据】\n{evidence_block}"
    )

    data = chat_json(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        model=settings.openai_model,
    )
    draft = _Draft.model_validate(data)

    paragraphs: list[CitedParagraph] = []
    for item in draft.paragraphs:
        text = item.text.strip()
        if not text:
            continue
        resolved = tuple(
            labels[label].chunk_id for label in item.evidence_ids if label in labels
        )
        # 只保留确实存在的要求编号，防止模型臆造出未提供的编号而虚增覆盖率
        answered = tuple(
            label for label in item.responds_to if label in requirement_labels
        )
        unsupported = item.is_unsupported or not resolved
        paragraphs.append(
            CitedParagraph(
                text=text if not unsupported or UNSUPPORTED_NOTICE in text
                else f"{UNSUPPORTED_NOTICE} {text}",
                evidence_ids=() if unsupported else resolved,
                responds_to=answered,
                is_unsupported=unsupported,
            )
        )

    if not paragraphs:
        return (
            CitedParagraph(
                text=f"{UNSUPPORTED_NOTICE}（章节「{heading}」未能基于现有证据生成内容）",
                evidence_ids=(),
                responds_to=tuple(label for label, _ in requirements),
                is_unsupported=True,
            ),
        )
    return tuple(paragraphs)
