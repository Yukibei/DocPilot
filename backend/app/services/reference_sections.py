"""参考资料章节定位、分页读取与证据检索。"""
from __future__ import annotations

import re
from bisect import bisect_right

from pydantic import BaseModel, Field

PAGE_MARKER = re.compile(r"(?m)^【PDF 第\s*(\d+)\s*页】\s*$")
CHAPTER_HEADING = re.compile(
    r"(?m)^(?P<label>第[一二三四五六七八九十百零〇两\d]+章)"
    r"(?P<separator>[、，,.．\s]+)(?P<title>[^\n]{0,120})$"
)
TOC_LEADER = re.compile(r"(?:\.{4,}|…{2,}|·{6,})")
QUERY_CHAPTER = re.compile(r"第[一二三四五六七八九十百零〇两\d]+章")

_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3,
    "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}


class ReferenceSection(BaseModel):
    section_id: str
    heading: str
    start_char: int
    end_char: int
    start_page: int | None = None
    end_page: int | None = None
    chars: int
    confidence: float = Field(ge=0, le=1)
    preview: str


class SectionWindow(BaseModel):
    section_id: str
    heading: str
    start_page: int | None = None
    end_page: int | None = None
    cursor: int
    next_cursor: int | None = None
    complete: bool
    text: str


class SearchHit(BaseModel):
    page: int | None = None
    start_char: int
    text: str


def locate_sections(text: str, query: str, limit: int = 6) -> list[ReferenceSection]:
    wanted = QUERY_CHAPTER.search(query)
    query_terms = _query_terms(query, wanted.group(0) if wanted else "")
    headings = list(CHAPTER_HEADING.finditer(text))
    pages = _page_positions(text)
    candidates: list[tuple[int, ReferenceSection]] = []
    for index, match in enumerate(headings):
        label = match.group("label")
        title = match.group("title").strip()
        if TOC_LEADER.search(title):
            continue
        if wanted and _chapter_number(label) != _chapter_number(wanted.group(0)):
            continue
        end = _section_end(headings, index, len(text))
        heading = f"{label}{match.group('separator').strip()}{title}".strip()
        score = _heading_score(match.group("separator"), title, query_terms)
        start_page = _page_at(pages, match.start())
        end_page = _page_at(pages, max(match.start(), end - 1))
        if start_page:
            score += 5
        section = ReferenceSection(
            section_id=f"section:{match.start()}:{end}",
            heading=heading,
            start_char=match.start(),
            end_char=end,
            start_page=start_page,
            end_page=end_page,
            chars=end - match.start(),
            confidence=min(0.99, max(0.35, score / 100)),
            preview=_clean_preview(text[match.start():min(end, match.start() + 320)]),
        )
        candidates.append((score, section))
    candidates.sort(key=lambda item: (-item[0], item[1].start_char))
    if candidates:
        return [item[1] for item in candidates[:limit]]
    if wanted:
        return []
    pages = _page_positions(text)
    return [ReferenceSection(
        section_id=f"section:0:{len(text)}",
        heading="全文",
        start_char=0,
        end_char=len(text),
        start_page=_page_at(pages, 0),
        end_page=_page_at(pages, max(0, len(text) - 1)),
        chars=len(text),
        confidence=0.9,
        preview=_clean_preview(text[:320]),
    )]


def read_section(
    text: str,
    section: ReferenceSection,
    cursor: int = 0,
    max_chars: int = 12_000,
) -> SectionWindow:
    safe_cursor = max(0, min(cursor, section.chars))
    size = max(1_000, min(max_chars, 16_000))
    absolute_start = section.start_char + safe_cursor
    absolute_end = min(section.end_char, absolute_start + size)
    next_cursor = absolute_end - section.start_char
    complete = absolute_end >= section.end_char
    return SectionWindow(
        section_id=section.section_id,
        heading=section.heading,
        start_page=section.start_page,
        end_page=section.end_page,
        cursor=safe_cursor,
        next_cursor=None if complete else next_cursor,
        complete=complete,
        text=text[absolute_start:absolute_end].strip(),
    )


def search_reference(text: str, query: str, limit: int = 8) -> list[SearchHit]:
    needle = query.strip()
    if not needle:
        return []
    pages = _page_positions(text)
    hits: list[SearchHit] = []
    for match in re.finditer(re.escape(needle), text, flags=re.IGNORECASE):
        start = max(0, match.start() - 180)
        end = min(len(text), match.end() + 260)
        hits.append(SearchHit(
            page=_page_at(pages, match.start()),
            start_char=match.start(),
            text=_clean_preview(text[start:end]),
        ))
        if len(hits) >= limit:
            break
    return hits


def section_from_id(text: str, section_id: str) -> ReferenceSection | None:
    match = re.fullmatch(r"section:(\d+):(\d+)", section_id)
    if not match:
        return None
    start, end = int(match.group(1)), int(match.group(2))
    if start < 0 or end <= start or end > len(text):
        return None
    heading_match = CHAPTER_HEADING.match(text, start)
    whole_document = start == 0 and end == len(text)
    if heading_match is None and not whole_document:
        return None
    if heading_match is not None:
        headings = list(CHAPTER_HEADING.finditer(text))
        heading_index = next(
            (index for index, item in enumerate(headings) if item.start() == start), None
        )
        if heading_index is None or _section_end(headings, heading_index, len(text)) != end:
            return None
    pages = _page_positions(text)
    return ReferenceSection(
        section_id=section_id,
        heading=heading_match.group(0).strip() if heading_match else "全文",
        start_char=start,
        end_char=end,
        start_page=_page_at(pages, start),
        end_page=_page_at(pages, end - 1),
        chars=end - start,
        confidence=0.95,
        preview=_clean_preview(text[start:min(end, start + 320)]),
    )


def _section_end(headings: list[re.Match[str]], index: int, text_length: int) -> int:
    current = _chapter_number(headings[index].group("label"))
    for following in headings[index + 1:]:
        if TOC_LEADER.search(following.group("title")):
            continue
        number = _chapter_number(following.group("label"))
        if current is None or number is None or number > current:
            return following.start()
    return text_length


def _heading_score(separator: str, title: str, terms: tuple[str, ...]) -> int:
    score = 50
    if "、" in separator or "，" in separator:
        score += 25
    score += min(20, sum(8 for term in terms if term in title.lower()))
    if 1 <= len(title) <= 50:
        score += 5
    return score


def _query_terms(query: str, chapter: str) -> tuple[str, ...]:
    cleaned = query.lower().replace(chapter.lower(), "") if chapter else query.lower()
    for word in ("内容", "摘要", "摘录", "提取", "原文", "放入", "文件", "新文档"):
        cleaned = cleaned.replace(word, " ")
    return tuple(term for term in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9_-]{2,}", cleaned) if term)


def _chapter_number(label: str) -> int | None:
    value = label.removeprefix("第").removesuffix("章")
    if value.isdigit():
        return int(value)
    if value == "十":
        return 10
    if "十" in value:
        left, right = value.split("十", 1)
        tens = _DIGITS.get(left, 1) if left else 1
        ones = _DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    return _DIGITS.get(value)


def _page_positions(text: str) -> tuple[list[int], list[int]]:
    positions: list[int] = []
    pages: list[int] = []
    for match in PAGE_MARKER.finditer(text):
        positions.append(match.start())
        pages.append(int(match.group(1)))
    return positions, pages


def _page_at(index: tuple[list[int], list[int]], offset: int) -> int | None:
    positions, pages = index
    slot = bisect_right(positions, offset) - 1
    return pages[slot] if slot >= 0 else None


def _clean_preview(value: str) -> str:
    return " ".join(value.split())[:520]


__all__ = [
    "ReferenceSection", "SectionWindow", "locate_sections", "read_section",
    "search_reference", "section_from_id",
]
