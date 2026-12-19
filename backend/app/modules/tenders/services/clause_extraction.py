"""“必须”条款召回、语义合并和确定性风险初分。"""
from __future__ import annotations

import hashlib
import re
from typing import Sequence

from app.modules.tenders.domain.models import (
    ClauseCategory,
    ClauseEvidence,
    MandatoryClause,
    PageText,
    RiskLevel,
)

_BOUNDARIES = "。！？；"
_ITEM_START = re.compile(
    r"(?m)^[ \t]*(?:(?:\d+(?:\.\d+){0,4})(?:[．.、]|\s)|[（(]\d+[）)]|"
    r"[一二三四五六七八九十]+、)"
)
_SCORING_MARKER = re.compile(
    r"评分标准|评审因素|评分因素|计分办法|得分|不得分|加分|扣分|\d+(?:\.\d+)?\s*分"
)


def _sentence_span(text: str, position: int, radius: int = 700) -> tuple[int, int]:
    left_limit = max(0, position - radius)
    starts = [text.rfind(mark, left_limit, position) for mark in _BOUNDARIES]
    start = max(starts) + 1
    ends = [index for mark in _BOUNDARIES if (index := text.find(mark, position)) >= 0]
    end = min(ends) + 1 if ends else min(len(text), position + radius)
    return start, end


def _semantic_span(
    text: str, position: int, item_starts: tuple[int, ...]
) -> tuple[int, int]:
    previous = [start for start in item_starts if start <= position]
    if previous:
        start = max(previous)
        following = [item for item in item_starts if item > start]
        end = min(following) if following else len(text)
        if position - start <= 1_000 and end - start <= 1_400:
            return start, end
    return _sentence_span(text, position)


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _clean(text: str) -> str:
    return re.sub(r"\s+", "", text).strip("；。") + "。"


def _classify(text: str) -> tuple[ClauseCategory, RiskLevel, str, float]:
    if "非依法必须招标" in text or "依法必须进行招标的项目" in text:
        return (
            ClauseCategory.EXCEPTION_OR_TERMINOLOGY,
            RiskLevel.INFO,
            "属于法律术语或适用范围说明，不应直接认定为废标条件",
            0.95,
        )
    if any(word in text for word in (
        "不得分", "评分", "计分", "得分", "评标", "报价", "基准价", "下浮系数"
    )):
        risk = RiskLevel.CRITICAL if "否决投标" in text else RiskLevel.MEDIUM
        return ClauseCategory.SCORING_CONDITION, risk, "涉及评审或计分条件", 0.88
    if any(word in text for word in ("资格", "资质", "投标人", "项目负责人", "许可证")):
        direct = any(word in text for word in ("否决投标", "无效", "不予通过", "不予认定"))
        return (
            ClauseCategory.QUALIFICATION_HARD,
            RiskLevel.CRITICAL if direct else RiskLevel.HIGH,
            "涉及投标资格或资格审查，应结合否决投标条款人工确认",
            0.9 if direct else 0.82,
        )
    if any(word in text for word in ("提供", "提交", "附", "上传", "签字", "盖章", "扫描件")):
        direct = any(word in text for word in ("否则", "无效", "不予认定", "否决投标"))
        return (
            ClauseCategory.MATERIAL_REQUIRED,
            RiskLevel.CRITICAL if direct else RiskLevel.HIGH,
            "涉及投标材料完整性或形式要求",
            0.88 if direct else 0.8,
        )
    if any(word in text for word in (
        "承包人", "施工", "履约", "合同", "监理", "质量", "工期", "支付",
        "环境保护", "水土保持", "安全生产", "保函", "索赔",
    )):
        return (
            ClauseCategory.PERFORMANCE_OBLIGATION,
            RiskLevel.LOW,
            "主要属于合同履约或施工管理义务，不等同于投标阶段自动否决",
            0.84,
        )
    return (
        ClauseCategory.OTHER_MANDATORY,
        RiskLevel.MEDIUM,
        "已召回强制性表述，尚需结合上下文章节人工判断",
        0.65,
    )


def _clause_id(page_number: int, start: int, text: str) -> str:
    source = f"{page_number}:{start}:{text}".encode("utf-8")
    return f"must_{hashlib.sha256(source).hexdigest()[:16]}"


def extract_mandatory_clauses(pages: Sequence[PageText]) -> tuple[MandatoryClause, ...]:
    """召回必须条款与评分项，保留页码和字符位置。"""
    clauses: list[MandatoryClause] = []
    for page in pages:
        positions = sorted({
            *(match.start() for match in re.finditer("必须", page.text)),
            *(match.start() for match in _SCORING_MARKER.finditer(page.text)),
        })
        item_starts = tuple(match.start() for match in _ITEM_START.finditer(page.text))
        spans = _merge_spans([
            _semantic_span(page.text, position, item_starts) for position in positions
        ])
        for start, end in spans:
            text = _clean(page.text[start:end])
            category, risk, reason, confidence = _classify(text)
            context_start, context_end = max(0, start - 160), min(len(page.text), end + 160)
            clauses.append(MandatoryClause(
                clause_id=_clause_id(page.page_number, start, text),
                text=text,
                category=category,
                risk_level=risk,
                reason=reason,
                confidence=confidence,
                evidence=ClauseEvidence(
                    page_number=page.page_number,
                    start_offset=start,
                    end_offset=end,
                    keyword="必须" if "必须" in text else "评分",
                    context=re.sub(r"\s+", " ", page.text[context_start:context_end]).strip(),
                ),
            ))
    return tuple(clauses)


__all__ = ["extract_mandatory_clauses"]
