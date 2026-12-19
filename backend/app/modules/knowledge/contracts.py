"""知识库检索与受约束生成的跨模块契约。

PostgreSQL 是原文事实源，Qdrant 只负责语义召回；本文件定义两者之上的共享数据结构，
供检索、生成、核验、组装四层通过接口通信，避免互相依赖实现细节。
"""
from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field


COLLECTION_NAME = "docpilot_knowledge_chunks_v1"
MEDIA_COLLECTION_NAME = "docpilot_knowledge_media_v1"
EMBEDDING_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
VECTOR_SIZE = 512
QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:16333")

UNSUPPORTED_NOTICE = "【资料未提供，需要人工补充】"

# 面向新项目投标：可直接迁移复用的证据
REUSABLE_POLICIES = frozenset({"adaptable_method", "quote_required"})
# 原项目专属事实、资源承诺与资质业绩，换项目后必须人工替换，禁止直接写入新文档
MANUAL_REVIEW_POLICIES = frozenset(
    {"same_project_only", "resource_commitment", "credential_evidence"}
)


class RetrievalQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question: str = Field(min_length=1)
    top_k: int = Field(default=8, ge=1, le=50)
    content_roles: tuple[str, ...] = Field(default=())
    reuse_policies: tuple[str, ...] = Field(default=())
    source_sha256s: tuple[str, ...] = Field(default=())


class Evidence(BaseModel):
    """一条可追溯证据：既有语义得分，也有回到原文的完整定位。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(default="")
    score: float
    section_path: tuple[str, ...] = Field(min_length=1)
    locator: str = Field(min_length=1)
    block_type: str = Field(min_length=1)
    content_role: str = Field(min_length=1)
    reuse_policy: str = Field(min_length=1)
    requirement_kind: str = Field(min_length=1)
    normalized_text: str = Field(min_length=1)

    @property
    def reusable_for_new_project(self) -> bool:
        return self.reuse_policy in REUSABLE_POLICIES

    @property
    def needs_manual_review(self) -> bool:
        return self.reuse_policy in MANUAL_REVIEW_POLICIES


class CitedParagraph(BaseModel):
    """生成的段落，每一段都必须挂上它所依据的证据。

    responds_to 记录本段响应的招标要求编号，用于核验招标要求是否被逐条覆盖——
    引用覆盖率只说明「有据」，不说明「答全了」，两者必须分开衡量。
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1)
    evidence_ids: tuple[str, ...] = Field(default=())
    responds_to: tuple[str, ...] = Field(default=())
    is_unsupported: bool = False


class GeneratedSection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    heading: str = Field(min_length=1)
    paragraphs: tuple[CitedParagraph, ...] = Field(min_length=1)


class VerificationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str = Field(min_length=1)
    detail: str = Field(min_length=1)
    paragraph_index: int = Field(ge=0)


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    citation_coverage: float = Field(ge=0.0, le=1.0)
    unsupported_claims: int = Field(ge=0)
    number_conflicts: int = Field(ge=0)
    unsupported_notices: int = Field(default=0, ge=0)
    requirement_total: int = Field(default=0, ge=0)
    requirement_answered: int = Field(default=0, ge=0)
    issues: tuple[VerificationIssue, ...] = Field(default=())

    @property
    def passed(self) -> bool:
        """无编造风险：不存在无依据断言，也不存在无法溯源的数字。"""
        return self.unsupported_claims == 0 and self.number_conflicts == 0

    @property
    def requirement_coverage(self) -> float:
        if not self.requirement_total:
            return 1.0
        return self.requirement_answered / self.requirement_total

    @property
    def complete(self) -> bool:
        """可直接交付：在无编造风险之外，还要求没有待补充缺口、招标要求全覆盖。"""
        return (
            self.passed
            and self.unsupported_notices == 0
            and self.requirement_answered >= self.requirement_total
        )

    @property
    def verdict(self) -> str:
        if not self.passed:
            return "blocked"
        return "passed" if self.complete else "needs_supplement"


class GenerationResult(BaseModel):
    """交给 DOCX 组装层的最终产物，证据附录与正文引用编号一一对应。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1)
    sections: tuple[GeneratedSection, ...] = Field(min_length=1)
    evidences: tuple[Evidence, ...] = Field(default=())
    verification: VerificationReport


class ProgressEvent(BaseModel):
    """面向界面的执行事件。

    只描述可验证的执行阶段与证据数量，不暴露模型的推理过程——
    技术要求明确禁止把隐藏思维链展示给用户。
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    stage: str = Field(min_length=1)
    detail: str = Field(min_length=1)
    percent: int = Field(ge=0, le=100)
