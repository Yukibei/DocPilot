"""基于标题证据和置信度的章节边界识别。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from app.modules.tenders.domain.models import ChapterKind, ChapterRange, PageText

_HEADING = re.compile(
    r"^\s*第\s*([一二三四五六七八九十百零〇两\d]+)\s*章[ \t　:：]*(.*?)\s*$"
)
_EXPECTED_TITLES: dict[int, tuple[str, ...]] = {
    1: ("招标公告", "招标邀请"),
    2: ("投标人须知",),
    3: ("评标", "评审"),
    4: ("合同条款", "合同格式"),
    5: ("工程量清单", "图纸"),
    6: ("工程量清单", "图纸"),
    7: ("技术标准", "技术要求"),
    8: ("图纸", "技术标准", "技术要求"),
    9: ("投标文件格式", "投标文件组成", "投标文件"),
}


@dataclass(frozen=True, slots=True)
class _Candidate:
    chapter_number: int
    title: str
    page_number: int
    confidence: float
    evidence: tuple[str, ...]


def _chinese_number(value: str) -> int | None:
    compact = value.replace("〇", "零").replace("两", "二")
    if compact.isdigit():
        return int(compact)
    digits = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
    if compact == "十":
        return 10
    if "十" in compact:
        left, right = compact.split("十", 1)
        tens = digits.get(left, 1) if left else 1
        units = digits.get(right, 0) if right else 0
        return tens * 10 + units
    if "百" in compact:
        left, right = compact.split("百", 1)
        hundreds = digits.get(left)
        tail = _chinese_number(right) if right else 0
        return None if hundreds is None or tail is None else hundreds * 100 + tail
    if len(compact) == 1:
        return digits.get(compact)
    return None


def _page_candidates(page: PageText) -> list[_Candidate]:
    lines = [line.strip() for line in page.text.splitlines() if line.strip()]
    matches: list[tuple[int, re.Match[str]]] = []
    for index, line in enumerate(lines):
        match = _HEADING.match(line)
        if match:
            matches.append((index, match))
    candidates: list[_Candidate] = []
    for line_index, match in matches:
        number = _chinese_number(match.group(1))
        if number is None:
            continue
        title = match.group(2).strip(" ：:.-—") or f"第{number}章"
        score = 0.45
        reasons = ["命中独立章节标题"]
        if line_index <= 5:
            score += 0.1
            reasons.append("标题位于页面前部")
        if len(matches) == 1:
            score += 0.15
            reasons.append("本页仅出现一个章节标题")
        elif len(matches) >= 3:
            score -= 0.3
            reasons.append("本页出现多个章节标题，疑似目录")
        if "目录" in page.text[:500]:
            score -= 0.25
            reasons.append("页面包含目录标记")
        expected = _EXPECTED_TITLES.get(number, ())
        if expected and any(keyword in title for keyword in expected):
            score += 0.2
            reasons.append("章节标题语义匹配")
        if len(title) <= 40:
            score += 0.05
        candidates.append(_Candidate(
            chapter_number=number,
            title=title,
            page_number=page.page_number,
            confidence=max(0.05, min(score, 0.99)),
            evidence=tuple(reasons),
        ))
    return candidates


def _kind(number: int) -> ChapterKind:
    if number == 3:
        return ChapterKind.EVALUATION
    if number == 9:
        return ChapterKind.BID_TEMPLATE
    return ChapterKind.OTHER


def detect_chapters(pages: Sequence[PageText]) -> tuple[ChapterRange, ...]:
    """识别最可信的正文章节，并用后续章节起始页推导结束页。"""
    if not pages:
        return ()
    candidates = [candidate for page in pages for candidate in _page_candidates(page)]
    selected: dict[int, _Candidate] = {}
    for candidate in candidates:
        current = selected.get(candidate.chapter_number)
        if current is None or (candidate.confidence, -candidate.page_number) > (
            current.confidence, -current.page_number
        ):
            selected[candidate.chapter_number] = candidate
    ordered = sorted(selected.values(), key=lambda item: item.page_number)
    ranges: list[ChapterRange] = []
    for candidate in ordered:
        immediate_next = selected.get(candidate.chapter_number + 1)
        if immediate_next is not None and immediate_next.page_number > candidate.page_number:
            later = [immediate_next.page_number]
        else:
            later = [
                item.page_number for item in ordered
                if item.page_number > candidate.page_number
                and item.chapter_number > candidate.chapter_number
            ]
        end_page = min(later) - 1 if later else pages[-1].page_number
        ranges.append(ChapterRange(
            chapter_number=candidate.chapter_number,
            title=candidate.title,
            kind=_kind(candidate.chapter_number),
            start_page=candidate.page_number,
            end_page=max(candidate.page_number, end_page),
            confidence=candidate.confidence,
            evidence=candidate.evidence,
        ))
    return tuple(ranges)


__all__ = ["detect_chapters"]
