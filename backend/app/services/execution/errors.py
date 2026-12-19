"""执行引擎异常与块 id 解析。"""
from __future__ import annotations

import re


class ExecuteError(RuntimeError):
    def __init__(self, message: str, op_index: int = -1):
        super().__init__(message)
        self.op_index = op_index


def blk_idx(bid: str) -> int:
    m = re.match(r"^blk_(\d+)$", bid or "")
    if not m:
        raise ExecuteError(f"非法块 id: {bid!r}")
    return int(m.group(1))

