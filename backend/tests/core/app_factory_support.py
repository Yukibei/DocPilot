"""应用工厂测试的强类型辅助结构。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True)
class TreeEntry:
    relative_path: str
    is_directory: bool
    modified_ns: int
    content: bytes


def snapshot_tree(root: Path) -> tuple[TreeEntry, ...]:
    return tuple(
        TreeEntry(
            relative_path=path.relative_to(root).as_posix() or ".",
            is_directory=path.is_dir(),
            modified_ns=path.stat().st_mtime_ns,
            content=b"" if path.is_dir() else path.read_bytes(),
        )
        for path in sorted([root, *root.rglob("*")])
    )
