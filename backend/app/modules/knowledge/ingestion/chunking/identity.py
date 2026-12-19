"""切片内容和身份的确定性哈希。"""
from __future__ import annotations

import re
from hashlib import sha256

from app.modules.knowledge.schemas import KnowledgeBlockType


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def make_content_hash(normalized_text: str) -> str:
    if not normalized_text.strip():
        raise ValueError("不能为空文本生成 content_hash")
    return sha256(normalized_text.encode("utf-8")).hexdigest()


def make_chunk_id(
    normalized_source_sha256: str,
    block_type: KnowledgeBlockType,
    location: str,
    content_hash: str,
) -> str:
    if SHA256_PATTERN.fullmatch(normalized_source_sha256) is None:
        raise ValueError("标准化源文档哈希无效")
    if SHA256_PATTERN.fullmatch(content_hash) is None:
        raise ValueError("切片内容哈希无效")
    if not location.strip():
        raise ValueError("切片位置不能为空")
    identity = "\x1f".join(
        (normalized_source_sha256, block_type.value, location, content_hash)
    )
    return sha256(identity.encode("utf-8")).hexdigest()


__all__ = ["make_chunk_id", "make_content_hash"]

