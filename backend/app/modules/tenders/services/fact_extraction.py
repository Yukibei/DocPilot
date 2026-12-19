"""从招标文件正文抽取带来源证据的项目事实。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Callable, Sequence

from app.modules.tenders.domain.models import PageText, TenderFact, TenderFacts

_Identity = Callable[[str], str]


def _plain(value: str) -> str:
    return re.sub(r"\s+", "", value).strip("：:；;，,。 ")


def _duration(value: str) -> str:
    digits = re.search(r"\d+", value)
    return f"{digits.group()}日历天" if digits else _plain(value)


def _date(value: str) -> str:
    match = re.search(r"(\d{4})[-年](\d{1,2})[-月](\d{1,2})日?", value)
    if not match:
        return _plain(value)
    year, month, day = match.groups()
    return f"{year}年{int(month)}月{int(day)}日"


def _money(value: str) -> str:
    compact = value.replace("，", ",").replace(",", "").replace(" ", "")
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(万元|元)", compact)
    if not match:
        return _plain(value)
    try:
        amount = Decimal(match.group(1))
        if match.group(2) == "万元":
            amount *= Decimal("10000")
    except InvalidOperation:
        return _plain(value)
    return f"人民币{amount:,.2f}元"


@dataclass(frozen=True, slots=True)
class _FactRule:
    key: str
    label: str
    patterns: tuple[re.Pattern[str], ...]
    normalize: _Identity
    placeholder: str
    confidence: float


def _patterns(*values: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(value) for value in values)


_RULES: tuple[_FactRule, ...] = (
    _FactRule(
        "project_name", "项目名称",
        _patterns(r"([^\s。；]{2,120}?工程)（项目名称）", r"项目名称[：:]\s*([^。；]{2,120})"),
        _plain, "【待填写：项目名称】", 0.96,
    ),
    _FactRule(
        "section_name", "标段名称",
        _patterns(r"([^\s。；]{2,120})（标段名称）(?:施工)?招标", r"标段名称[：:]\s*([^。；]{2,120})"),
        _plain, "【待填写：标段名称】", 0.94,
    ),
    _FactRule(
        "tenderer", "招标人",
        _patterns(r"招标人[：:]\s*(.{2,120}?)(?=\s*招标代理机构[：:]|\s*日期[：:]|$)"),
        _plain, "【待填写：招标人】", 0.96,
    ),
    _FactRule(
        "agent", "招标代理机构",
        _patterns(r"招标代理机构[：:]\s*(.{2,120}?)(?=\s*日期[：:]|$)"),
        _plain, "【待填写：招标代理机构】", 0.96,
    ),
    _FactRule(
        "transaction_no", "交易编号",
        _patterns(r"(?:招标投标)?交易编号[：:]\s*([A-Za-z0-9_-]{5,100})"),
        _plain, "【待填写：交易编号】", 0.97,
    ),
    _FactRule(
        "location", "建设地点",
        _patterns(r"建设地点[：:]\s*([^。；]{2,300})"),
        _plain, "【待填写：建设地点】", 0.9,
    ),
    _FactRule(
        "project_type", "项目类型",
        _patterns(r"(?:项目类型|工程类型|建设性质)[：:]\s*([^。；]{2,120})"),
        _plain, "【待填写：项目类型】", 0.86,
    ),
    _FactRule(
        "construction_scale", "建设规模",
        _patterns(r"建设规模[：:]\s*([^。；]{2,500})"),
        _plain, "【待填写：建设规模】", 0.9,
    ),
    _FactRule(
        "structure_type", "结构类型",
        _patterns(r"(?:结构类型|建筑结构)[：:]\s*([^。；]{2,120})"),
        _plain, "【待填写：结构类型】", 0.86,
    ),
    _FactRule(
        "steel_quantity", "钢结构工程量",
        _patterns(r"(?:钢结构工程量|钢结构用量|钢材用量)[：:]?\s*([^。；]{2,160})"),
        _plain, "【待填写：钢结构工程量】", 0.84,
    ),
    _FactRule(
        "span_height", "跨度/高度",
        _patterns(r"(?:跨度\s*[/、和及]\s*高度|跨度高度)[：:]?\s*([^。；]{2,180})"),
        _plain, "【待填写：跨度/高度】", 0.8,
    ),
    _FactRule(
        "qualification", "资质要求",
        _patterns(r"(?:资质要求|资质等级|资质条件)[：:]\s*([^。；]{5,400})"),
        _plain, "【待填写：资质要求】", 0.9,
    ),
    _FactRule(
        "scope", "招标范围",
        _patterns(
            r"项目基本情况[：:]\s*(.{10,500}?具体以.{0,100}?为准)",
            r"招标范围[：:]\s*(.{10,500}?)(?=。\s|$)",
        ),
        _plain, "【待填写：招标范围】", 0.82,
    ),
    _FactRule(
        "ceiling_price", "最高投标限价",
        _patterns(
            r"(?:本项目)?招标控制价\s*([0-9，,]+(?:\.[0-9]+)?\s*元)",
            r"投标总价最高投标限价[：:]?\s*([0-9，,]+(?:\.[0-9]+)?\s*万元?)",
        ),
        _money, "【待填写：最高投标限价】", 0.94,
    ),
    _FactRule(
        "duration", "计划工期",
        _patterns(r"(?:计划工期|工期要求)[：:]\s*(\d+\s*(?:日历天|天\s*[（(]日历日))"),
        _duration, "【待填写：计划工期】", 0.95,
    ),
    _FactRule(
        "planned_start", "计划开工日期",
        _patterns(r"计划开工日期[：:]\s*(\d{4}[-年]\d{1,2}[-月]\d{1,2}日?)"),
        _date, "【待填写：计划开工日期】", 0.96,
    ),
    _FactRule(
        "planned_finish", "计划完工日期",
        _patterns(r"计划(?:合同)?完[（(]?交[）)]?工日期[：:]\s*(\d{4}[-年]\d{1,2}[-月]\d{1,2}日?)"),
        _date, "【待填写：计划完工日期】", 0.96,
    ),
    _FactRule(
        "quality", "质量要求",
        _patterns(r"质量(?:（保修）)?要求[：:]\s*([^。；]{5,400})"),
        _plain, "【待填写：质量要求】", 0.88,
    ),
    _FactRule(
        "validity", "投标有效期",
        _patterns(r"投标有效期\s*[：:]?\s*(\d+\s*日历天)"),
        _duration, "【待填写：投标有效期】", 0.94,
    ),
    _FactRule(
        "guarantee", "投标保证金",
        _patterns(r"投标保证金的金额[：:]\s*([0-9，,]+(?:\.[0-9]+)?\s*元(?:人民币)?)"),
        _money, "【待填写：投标保证金】", 0.96,
    ),
)


def _extract_rule(rule: _FactRule, pages: Sequence[PageText]) -> TenderFact:
    for page in pages:
        flattened = re.sub(r"\s+", " ", page.text)
        for pattern in rule.patterns:
            match = pattern.search(flattened)
            if match:
                return TenderFact(
                    key=rule.key,
                    label=rule.label,
                    value=rule.normalize(match.group(1)),
                    source_page=page.page_number,
                    source_text=match.group(0).strip(),
                    confidence=rule.confidence,
                    confirmed=False,
                    placeholder=rule.placeholder,
                )
    return TenderFact(
        key=rule.key,
        label=rule.label,
        confidence=0,
        confirmed=False,
        placeholder=rule.placeholder,
    )


def extract_tender_facts(pages: Sequence[PageText]) -> TenderFacts:
    """按字段规则抽取项目事实；未命中字段显式保留占位符。"""
    return TenderFacts(items=tuple(_extract_rule(rule, pages) for rule in _RULES))


__all__ = ["extract_tender_facts"]
