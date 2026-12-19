"""图片 OCR 与 PDF 页面渲染。"""
from __future__ import annotations

import shutil
import subprocess
import threading
from numbers import Real
from pathlib import Path
from typing import Callable, cast


class OcrError(RuntimeError):
    """OCR 引擎或页面渲染不可用。"""


_OcrEngine = Callable[[str], tuple[object, float]]
_engine: _OcrEngine | None = None
_engine_lock = threading.Lock()


def _get_engine() -> _OcrEngine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                try:
                    from rapidocr_onnxruntime import RapidOCR
                except ImportError as exc:
                    raise OcrError("OCR 引擎未安装，请安装 rapidocr-onnxruntime") from exc
                _engine = cast(_OcrEngine, RapidOCR())
    if _engine is None:
        raise OcrError("OCR 引擎初始化失败")
    return _engine


def recognize_image(image_path: Path) -> tuple[str, float]:
    result, _ = _get_engine()(str(image_path))
    if not isinstance(result, list):
        return "", 0.0
    lines: list[str] = []
    scores: list[float] = []
    for item in result:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        text = item[1] if isinstance(item[1], str) else ""
        score = float(item[2]) if isinstance(item[2], Real) else 0.0
        if text.strip():
            lines.append(text.strip())
            scores.append(max(0.0, min(1.0, score)))
    return "\n".join(lines), (sum(scores) / len(scores) if scores else 0.0)


def render_pdf_page(source_pdf: Path, page_number: int, output_dir: Path) -> Path:
    executable = shutil.which("pdftoppm")
    if executable is None:
        raise OcrError("未找到 pdftoppm，无法渲染扫描页进行 OCR")
    output_dir.mkdir(parents=True, exist_ok=True)
    prefix = output_dir / f"ocr-{page_number}"
    completed = subprocess.run(
        [
            executable,
            "-f",
            str(page_number),
            "-l",
            str(page_number),
            "-singlefile",
            "-jpeg",
            "-r",
            "180",
            str(source_pdf),
            str(prefix),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    image = prefix.with_suffix(".jpg")
    if completed.returncode != 0 or not image.exists():
        detail = (completed.stderr or completed.stdout or "未知错误")[:500]
        raise OcrError(f"扫描页渲染失败：{detail}")
    return image


__all__ = ["OcrError", "recognize_image", "render_pdf_page"]
