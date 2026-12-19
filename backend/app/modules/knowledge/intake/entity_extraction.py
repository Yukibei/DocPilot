"""历史技术资料工程实体的确定性抽取。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field


class DocumentEntity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,99}$")
    label: str = Field(min_length=1, max_length=100)
    value: str | None = None
    source_text: str | None = None
    confidence: float = Field(ge=0, le=1)
    placeholder: str = Field(min_length=1)


_Normalize = Callable[[str], str]


def _plain(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" ：:；;，,。\t")


@dataclass(frozen=True, slots=True)
class _EntityRule:
    key: str
    label: str
    patterns: tuple[re.Pattern[str], ...]
    normalize: _Normalize = _plain
    confidence: float = 0.86


def _rule(key: str, label: str, *patterns: str, confidence: float = 0.86) -> _EntityRule:
    return _EntityRule(
        key,
        label,
        tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns),
        confidence=confidence,
    )


_RULES: tuple[_EntityRule, ...] = (
    _rule("project_name", "项目名称", r"(?:项目|工程)名称[：:]\s*([^\n。；]{2,120})", confidence=0.95),
    _rule("project_type", "项目类型", r"项目类型[：:]\s*([^\n。；]{2,80})"),
    _rule("engineering_location", "工程地点", r"(?:工程|建设)地点[：:]\s*([^\n。；]{2,160})"),
    _rule("structure_type", "结构类型", r"结构类型[：:]\s*([^\n。；]{2,100})"),
    _rule("building_height", "建筑高度", r"(?:建筑高度|建筑总高)[：:]?\s*([0-9]+(?:\.[0-9]+)?\s*(?:m|米))", confidence=0.9),
    _rule("building_span", "最大跨度", r"(?:最大)?跨度[：:]?\s*([0-9]+(?:\.[0-9]+)?\s*(?:m|米))", confidence=0.9),
    _rule("eave_height", "檐口高度", r"檐高(?:度)?[：:]?\s*([0-9]+(?:\.[0-9]+)?\s*(?:m|米))"),
    _rule("steel_quantity", "钢结构总量", r"(?:钢结构总量|钢结构工程量|钢材用量)[：:]?\s*([0-9,.]+\s*(?:吨|t))", confidence=0.9),
    _rule("steel_grade", "钢材材质", r"(?:钢材|钢板)材质[：:]?\s*([A-Z0-9-]{2,30})"),
    _rule("fire_resistance", "耐火等级", r"耐火等级[：:]?\s*([^\n。；]{2,80})"),
    _rule("corrosion_protection", "防腐体系", r"(?:防腐|涂装)体系[：:]?\s*([^\n。；]{2,160})"),
    _rule("construction_period", "计划工期", r"(?:计划工期|工期要求)[：:]?\s*([^\n。；]{2,80})"),
    _rule("quality_target", "质量目标", r"质量(?:目标|要求)[：:]?\s*([^\n。；]{2,160})"),
    _rule("construction_method", "施工方法", r"施工方法[：:]?\s*([^\n。；]{2,160})"),
    _rule("hoisting_method", "吊装方法", r"吊装(?:方法|方案)[：:]?\s*([^\n。；]{2,160})"),
    _rule("welding_level", "焊接等级", r"焊接(?:等级|质量等级)[：:]?\s*([^\n。；]{2,80})"),
    _rule("bolt_grade", "螺栓等级", r"(?:高强)?螺栓(?:等级|型号)[：:]?\s*([^\n。；]{2,80})"),
    _rule("main_equipment", "主要机械设备", r"(?:主要)?机械设备[：:]?\s*([^\n。；]{2,200})"),
    _rule("labor_count", "劳动力规模", r"(?:劳动力|人员配置|高峰人数)[：:]?\s*([0-9]+\s*人)"),
    _rule("component_types", "构件类型", r"(?:主要)?构件(?:类型|组成)[：:]?\s*([^\n。；]{2,200})"),
    _rule("foundation_form", "基础形式", r"基础(?:形式|类型)[：:]?\s*([^\n。；]{2,120})"),
    _rule("floor_system", "楼板体系", r"(?:楼板|组合楼板)体系[：:]?\s*([^\n。；]{2,120})"),
    _rule("curtain_wall", "幕墙体系", r"幕墙(?:体系|形式)[：:]?\s*([^\n。；]{2,120})"),
    _rule("roof_system", "屋面体系", r"屋面(?:体系|形式)[：:]?\s*([^\n。；]{2,120})"),
    _rule("schedule_milestones", "进度里程碑", r"进度(?:计划|里程碑)[：:]?\s*([^\n。；]{2,200})"),
    _rule("weather_conditions", "气候条件", r"(?:气候|季节性施工|气象)条件[：:]?\s*([^\n。；]{2,160})"),
    _rule("risk_categories", "风险工程类别", r"(?:危险性较大|危大)工程[：:]?\s*([^\n。；]{2,200})"),
    _rule("major_difficulties", "施工重难点", r"(?:施工)?重难点[：:]?\s*([^\n。；]{2,240})"),
    _rule("safety_measures", "安全措施", r"安全(?:技术)?措施[：:]?\s*([^\n。；]{2,240})"),
    _rule("quality_measures", "质量措施", r"质量(?:控制|保证)措施[：:]?\s*([^\n。；]{2,240})"),
    _rule("acceptance_standard", "验收标准", r"(?:验收|检验)标准[：:]?\s*([^\n。；]{2,160})"),
    _rule("design_unit", "设计单位", r"设计单位[：:]\s*([^\n。；]{2,120})"),
    _rule("owner", "建设单位", r"(?:建设单位|业主)[：:]\s*([^\n。；]{2,120})"),
    _rule("contractor", "施工单位", r"(?:施工单位|承包单位)[：:]\s*([^\n。；]{2,120})"),
    _rule("drawing_number", "图纸编号", r"图纸编号[：:]?\s*([A-Z0-9._-]{2,80})"),
    _rule("standard_number", "规范编号", r"(?:规范|标准)编号[：:]?\s*([A-Z0-9./-]{2,80})"),
)


def extract_entities(text: str) -> tuple[DocumentEntity, ...]:
    """返回完整实体目录；未命中字段保留待补充占位符。"""
    entities: list[DocumentEntity] = []
    for rule in _RULES:
        value: str | None = None
        source: str | None = None
        for pattern in rule.patterns:
            match = pattern.search(text)
            if match:
                source = match.group(0).strip()
                value = rule.normalize(match.group(1))
                if value:
                    break
        entities.append(DocumentEntity(
            key=rule.key,
            label=rule.label,
            value=value,
            source_text=source,
            confidence=rule.confidence if value else 0,
            placeholder=f"【待补充：{rule.label}】",
        ))
    return tuple(entities)


__all__ = ["DocumentEntity", "extract_entities"]
