"""文档块 ID 工具。"""
from __future__ import annotations

import re

_BLK_RE = re.compile(r"^blk_(\d+)$")


def blk_idx(bid: str) -> int:
    m = _BLK_RE.match(bid or "")
    if not m:
        raise ValueError(f"非法块 id: {bid!r}")
    return int(m.group(1))
