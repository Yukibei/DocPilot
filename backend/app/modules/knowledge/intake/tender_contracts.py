"""招标文件解析契约。

招标文件与知识库素材角色相反：它是甲方提出的要求，用来驱动生成，
绝不能作为可引用证据混入知识库，否则会把甲方要求抄成我方承诺。
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class TenderRequirement(BaseModel):
    """一条需要在标书中作出应答的要求。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    is_disqualifying: bool = False


class TenderSection(BaseModel):
    """一个应答章节，以及它需要覆盖的全部要求。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    heading: str = Field(min_length=1)
    summary: str = Field(default="")
    requirements: tuple[TenderRequirement, ...] = Field(default=())
    retrieval_queries: tuple[str, ...] = Field(default=())


class TenderProfile(BaseModel):
    """招标文件的关键信息，用于生成时锁定项目背景。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    project_name: str = Field(default="")
    owner: str = Field(default="")
    structure_type: str = Field(default="")
    duration: str = Field(default="")
    quality_target: str = Field(default="")


class TenderOutline(BaseModel):
    """招标文件解析结果：项目画像 + 应答任务清单 + 废标风险提示。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_filename: str = Field(min_length=1)
    profile: TenderProfile
    sections: tuple[TenderSection, ...] = Field(default=())
    disqualifying_risks: tuple[TenderRequirement, ...] = Field(default=())

    @property
    def requirement_count(self) -> int:
        return sum(len(section.requirements) for section in self.sections)
