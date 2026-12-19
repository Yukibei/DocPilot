"""本地文件对象存储，供离线开发与端口测试使用。"""
from __future__ import annotations

import asyncio
import shutil
from collections.abc import Iterator
from pathlib import Path


class FilesystemObjectStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if self._root not in path.parents:
            raise ValueError("对象键越界")
        return path

    async def object_exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)

    async def upload_file(self, key: str, path: Path, content_type: str) -> None:
        del content_type
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copyfile, path, target)

    async def copy_object(self, source_key: str, target_key: str) -> None:
        target = self._path(target_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copyfile, self._path(source_key), target)

    async def delete_object(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            await asyncio.to_thread(path.unlink)

    def iter_object(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        with self._path(key).open("rb") as stream:
            while chunk := stream.read(chunk_size):
                yield chunk

    async def close(self) -> None:
        return None


__all__ = ["FilesystemObjectStorage"]
