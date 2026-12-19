"""参考资料分块与轻量词法检索。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.store import Session

CHUNK_CHARS = 4_000
CHUNK_OVERLAP = 240
MAX_CONTEXT_CHARS = 24_000


@dataclass(frozen=True, slots=True)
class RankedChunk:
    asset_id: str
    asset_name: str
    index: int
    text: str
    score: int


def build_reference_context(
    session: Session,
    query: str,
    max_chars: int = MAX_CONTEXT_CHARS,
) -> str:
    terms = _query_terms(query)
    candidates: list[RankedChunk] = []
    for asset in session.assets.values():
        if asset.kind != "reference":
            continue
        text = session.read_reference_text(asset.asset_id)
        for index, chunk in enumerate(_chunks(text)):
            candidates.append(RankedChunk(
                asset_id=asset.asset_id,
                asset_name=asset.name,
                index=index,
                text=chunk,
                score=_score(chunk, asset.name, terms, index),
            ))
    if not candidates:
        return "（本会话尚未上传参考资料）"
    candidates.sort(key=lambda item: (-item.score, item.asset_name, item.index))
    selected: list[str] = []
    used = 0
    for item in candidates:
        header = f"## 参考资料《{item.asset_name}》片段 {item.index + 1}\n"
        remaining = max_chars - used - len(header)
        if remaining <= 200:
            break
        body = item.text[:remaining]
        selected.append(header + body)
        used += len(header) + len(body)
    return "\n\n".join(selected)


def build_reference_catalog(session: Session) -> str:
    references = [asset for asset in session.assets.values() if asset.kind == "reference"]
    if not references:
        return "（本会话尚未上传参考资料）"
    return "\n".join(
        f"- asset_id={asset.asset_id}：《{asset.name}》"
        f"（{asset.content_type}，已提取 {asset.text_chars} 字符）"
        for asset in references
    )


def _chunks(text: str) -> list[str]:
    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + CHUNK_CHARS, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind("\n", start + CHUNK_CHARS // 2, end)
            if boundary > start:
                end = boundary
        chunks.append(normalized[start:end].strip())
        if end >= len(normalized):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return [chunk for chunk in chunks if chunk]


def _query_terms(query: str) -> tuple[str, ...]:
    raw = re.findall(r"[a-z0-9_.-]{2,}|[\u4e00-\u9fff]{2,}", query.lower())
    terms: set[str] = set(raw)
    for value in raw:
        if re.fullmatch(r"[\u4e00-\u9fff]+", value) and len(value) > 4:
            terms.update(value[index:index + 3] for index in range(len(value) - 2))
    return tuple(sorted(terms, key=len, reverse=True))


def _score(text: str, name: str, terms: tuple[str, ...], index: int) -> int:
    if not terms:
        return max(1, 20 - index)
    haystack = text.lower()
    filename = name.lower()
    score = sum(min(len(term), 8) * haystack.count(term) for term in terms)
    score += sum(20 for term in terms if term in filename)
    return score


__all__ = ["MAX_CONTEXT_CHARS", "build_reference_catalog", "build_reference_context"]
