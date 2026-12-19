"""一次执行中打开的文档上下文。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, List, Tuple

from app.models.store import AssetMeta
from app.services.execution.errors import ExecuteError, blk_idx
from app.services.parser import iter_body_blocks


class DocCtx:
    """一次执行中某文件的打开状态。"""

    def __init__(
        self,
        file_id: str,
        doc,
        tmp_path: Path,
        asset_root: Path,
        assets: dict[str, AssetMeta],
    ):
        self.file_id = file_id
        self.doc = doc
        self.tmp_path = tmp_path
        self.asset_root = asset_root
        self.assets = assets
        self.blocks: List[Tuple[str, Any]] = iter_body_blocks(doc)
        self.package_updates: list[Callable[[Path], None]] = []

    def el(self, bid: str):
        i = blk_idx(bid)
        if i >= len(self.blocks):
            raise ExecuteError(f"{self.file_id} 中不存在 {bid}")
        el = self.blocks[i][1]
        if el.getparent() is None:
            raise ExecuteError(f"{bid} 已被此前的操作删除，操作冲突")
        return el

    def kind(self, bid: str) -> str:
        return self.blocks[blk_idx(bid)][0]

    def asset_path(self, asset_id: str) -> Path:
        asset = self.assets.get(asset_id)
        if asset is None:
            raise ExecuteError(f"图片资产不存在: {asset_id}")
        return self.asset_root / f"{asset.asset_id}{asset.extension}"

    def add_package_update(self, update: Callable[[Path], None]) -> None:
        self.package_updates.append(update)

    def save_with_package_updates(self, path: Path) -> None:
        self.doc.save(str(path))
        for update in self.package_updates:
            update(path)

    def range_els(self, start: str, end: str) -> List[Any]:
        s, e = blk_idx(start), blk_idx(end)
        if s > e:
            raise ExecuteError(f"范围颠倒: {start} > {end}")
        out = []
        for i in range(s, min(e, len(self.blocks) - 1) + 1):
            el = self.blocks[i][1]
            if el.getparent() is None:
                raise ExecuteError(f"blk_{i} 已被删除，操作冲突")
            out.append(el)
        return out
