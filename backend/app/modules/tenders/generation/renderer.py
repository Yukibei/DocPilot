"""将 PDF 指定页渲染为可嵌入 Word 的原页图像。"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from app.modules.tenders.generation.models import GenerationChapter

_PAGE_NUMBER = re.compile(r"-(\d+)\.jpg$", re.IGNORECASE)


class PdfPageRenderError(RuntimeError):
    """原页渲染失败。"""


def _page_number(path: Path) -> int:
    match = _PAGE_NUMBER.search(path.name)
    return int(match.group(1)) if match else 0


def render_chapter_pages(
    source_pdf: Path,
    chapter: GenerationChapter,
    output_dir: Path,
    dpi: int = 144,
) -> tuple[Path, ...]:
    executable = shutil.which("pdftoppm")
    if executable is None:
        raise PdfPageRenderError("未找到 pdftoppm，无法生成第三章原页 Word")
    output_dir.mkdir(parents=True, exist_ok=True)
    prefix = output_dir / "page"
    completed = subprocess.run(
        [
            executable,
            "-f", str(chapter.start_page),
            "-l", str(chapter.end_page),
            "-jpeg", "-r", str(dpi),
            str(source_pdf), str(prefix),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "未知错误")[:1000]
        raise PdfPageRenderError(f"第三章原页渲染失败：{detail}")
    images = tuple(sorted(output_dir.glob("page-*.jpg"), key=_page_number))
    expected = chapter.end_page - chapter.start_page + 1
    if len(images) != expected:
        raise PdfPageRenderError(f"第三章应渲染{expected}页，实际得到{len(images)}页")
    return images


__all__ = ["PdfPageRenderError", "render_chapter_pages"]
