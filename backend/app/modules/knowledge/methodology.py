"""技术方案总览接口。

面向评审演示：把知识库构建流水线、标签标注方法、防编造机制这三件事
以真实运行数据呈现，避免用口头描述代替可验证的事实。
"""
from __future__ import annotations

import json
from pathlib import Path

from app.config import settings

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field


router = APIRouter(prefix="/methodology", tags=["knowledge"])

REVIEW_REPORT = settings.workspace / "knowledge/labeling-review.json"


class PipelineStage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    detail: str
    metric: str = ""


class LabelRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    order: int
    condition: str
    policy: str
    policy_label: str


class EvolutionStage(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    stage: str
    detail: str
    same_project_only: int
    quote_required: int
    adaptable_method: int


class DowngradedCase(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    chunk_id: str
    reason: str


class GuardRail(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    mechanism: str
    enforced_by: str


class Methodology(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pipeline: tuple[PipelineStage, ...]
    label_rules: tuple[LabelRule, ...]
    evolution: tuple[EvolutionStage, ...] = Field(default=())
    downgraded_cases: tuple[DowngradedCase, ...] = Field(default=())
    reviewed_count: int = 0
    downgraded_count: int = 0
    guardrails: tuple[GuardRail, ...]


PIPELINE = (
    PipelineStage(name="格式归一", detail="原始文件后缀为 .docx，实为旧版 Word 二进制，经 LibreOffice 转标准 OOXML", metric="210.7 MB"),
    PipelineStage(name="结构解析", detail="按标题层级还原章节树，识别段落、表格、图片占位与来源位置", metric="12 章 / 548 章节路径"),
    PipelineStage(name="确定性清洗", detail="剔除目录重复、页眉页脚重复、空白与不可见控制字符", metric="规则驱动，可复现"),
    PipelineStage(name="语义切片", detail="按标题路径切分段落、按表格行切分表格，保留段落号与行号", metric="1216 个切片"),
    PipelineStage(name="标签标注", detail="规则粗筛 + 模型复核，判定内容角色与复用策略", metric="三层判定"),
    PipelineStage(name="事实源入库", detail="单事务写入 PostgreSQL，Manifest 校验，失败整体回滚", metric="1216 条"),
    PipelineStage(name="向量索引", detail="BAAI/bge-small-zh-v1.5 本地推理，512 维，写入 Qdrant 并校验 chunk_id 对齐", metric="1200 个向量点"),
)

LABEL_RULES = (
    LabelRule(order=1, condition="导航块（目录、页眉页脚残留）", policy="structure_only", policy_label="仅结构"),
    LabelRule(order=2, condition="章节属于「资信部分」", policy="credential_evidence", policy_label="资质业绩"),
    LabelRule(order=3, condition="命中项目实体词：项目名/地块编号/地名/参建单位/年份/岗位人员/中标信息", policy="same_project_only", policy_label="旧项目专属"),
    LabelRule(order=4, condition="命中资源词：组织机构、劳动力配置、设备投入、拟投入数量", policy="resource_commitment", policy_label="资源承诺"),
    LabelRule(order=5, condition="是表格，或命中技术依据：规范号 GB/JGJ/CECS、材质牌号 Q355B、数值带单位", policy="quote_required", policy_label="需原文引用"),
    LabelRule(order=6, condition="以上均不命中", policy="adaptable_method", policy_label="可迁移方法"),
)

GUARDRAILS = (
    GuardRail(
        name="证据封闭",
        mechanism="编写模型只能看到检索出的证据，用 E1/E2 短编号引用，本地映射回真实 chunk_id",
        enforced_by="提示词约束 + 编号映射",
    ),
    GuardRail(
        name="数字回查",
        mechanism="抽取生成文本中的每个数字，逐个回查其所引证据原文，找不到即记为未溯源",
        enforced_by="纯代码规则，不依赖模型自评",
    ),
    GuardRail(
        name="跨项目拦截",
        mechanism="引用了旧项目专属证据的段落被单独标记，提示只可借鉴方法、不可照搬事实",
        enforced_by="标签体系 + 核验器",
    ),
    GuardRail(
        name="产出门禁",
        mechanism="核验不通过时文件改名为「拦截稿」，退出码非零，绝不产出看似正常的正式件",
        enforced_by="生成入口统一裁决",
    ),
)


def _load_review() -> dict[str, object]:
    if not REVIEW_REPORT.exists():
        return {}
    return json.loads(REVIEW_REPORT.read_text(encoding="utf-8"))


@router.get("", response_model=Methodology)
async def read_methodology() -> Methodology:
    review = _load_review()
    return Methodology(
        pipeline=PIPELINE,
        label_rules=LABEL_RULES,
        evolution=tuple(
            EvolutionStage.model_validate(item) for item in review.get("evolution", [])
        ),
        downgraded_cases=tuple(
            DowngradedCase.model_validate(item)
            for item in review.get("downgraded", [])[:12]
        ),
        reviewed_count=int(review.get("reviewed_count", 0)),
        downgraded_count=int(review.get("downgraded_count", 0)),
        guardrails=GUARDRAILS,
    )
