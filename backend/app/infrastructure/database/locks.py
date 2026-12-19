"""数据库事务级 advisory lock 键生成。"""
from __future__ import annotations

import hashlib


def advisory_lock_key(*parts: object) -> int:
    scope = ":".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(scope).digest()[:8], "big", signed=True)


__all__ = ["advisory_lock_key"]
