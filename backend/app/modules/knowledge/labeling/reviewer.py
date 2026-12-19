"""标签复核：用模型二次判定「可复用」切片是否混入了项目专属事实。

风险是非对称的——把旧项目事实误判成可复用，会让原项目的项目名、工期、人员、
业绩被抄进新项目标书；反过来把可复用内容误判成专属，只是少用一条证据。
因此复核只针对判为可复用的切片，宁可收紧，不放过。
"""
from __future__ import annotations

import logging

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.services.llm import chat_json


BATCH_SIZE = 15
TEXT_LIMIT = 420

SYSTEM_PROMPT = """你是投标文件合规审查助手。用户会给出若干段落，这些段落已被初步判定为
「可复用到其他项目」。请逐段复核，判断它是否实际包含【项目专属事实】。

属于项目专属事实（换到新项目必须替换）：
- 具体项目名称、地块编号、工程地点
- 具体参建单位名称（业主、总包、设计、监理等）
- 具体日期、年份、总工期天数
- 具体人员姓名或岗位任命
- 该工程特有的业绩、奖项、合同金额、中标信息
- 该工程特有的工程量数据（如本工程钢结构总量、建筑面积、跨度）

不属于项目专属事实（可以复用）：
- 通用施工方法、工艺流程、技术措施
- 国家或行业规范条文、标准编号、技术指标
- 通用的质量、安全、环保管理制度

判断从严：只要含有上述任一专属事实，project_specific 就为 true。
必须返回 JSON 对象：
{"verdicts":[{"id":"C1","project_specific":true,"reason":"出现具体参建单位名称"}]}
"""


class ReviewCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str
    text: str


class ReviewVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str
    project_specific: bool
    reason: str = ""


class _Verdict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = ""
    project_specific: bool = False
    reason: str = ""


class _Batch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    verdicts: tuple[_Verdict, ...] = Field(default=())


def _review_batch(batch: tuple[ReviewCandidate, ...]) -> tuple[ReviewVerdict, ...]:
    labels = {f"C{index}": item for index, item in enumerate(batch, start=1)}
    listing = "\n\n".join(
        f"[{label}] {item.text[:TEXT_LIMIT]}" for label, item in labels.items()
    )
    data = chat_json(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": listing},
        ],
        model=settings.openai_model,
    )
    parsed = _Batch.model_validate(data)
    results: list[ReviewVerdict] = []
    for verdict in parsed.verdicts:
        item = labels.get(verdict.id)
        if item is None:
            continue
        results.append(
            ReviewVerdict(
                chunk_id=item.chunk_id,
                project_specific=verdict.project_specific,
                reason=verdict.reason[:120],
            )
        )
    return tuple(results)


def review_candidates(
    candidates: tuple[ReviewCandidate, ...],
    logger: logging.Logger,
) -> tuple[ReviewVerdict, ...]:
    """分批复核。单批失败不影响整体，失败批次保持原判并记录日志。"""
    verdicts: list[ReviewVerdict] = []
    total = len(candidates)
    for start in range(0, total, BATCH_SIZE):
        batch = candidates[start : start + BATCH_SIZE]
        try:
            verdicts.extend(_review_batch(batch))
        except Exception:
            logger.exception("第 %d-%d 条复核失败，保持原判", start + 1, start + len(batch))
        logger.info("已复核 %d/%d", min(start + BATCH_SIZE, total), total)
    return tuple(verdicts)
