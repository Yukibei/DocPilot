"""招标文件格式校验与统一 PDF 规范化。"""
from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from docx import Document

from app.services.converter import ConvertError, doc_to_docx, docx_to_pdf
from app.modules.tenders.services.pdf_parser import TenderPdfError, inspect_pdf

SUPPORTED_SOURCE_SUFFIXES = frozenset({
    ".pdf", ".doc", ".docx", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff",
})
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}


class TenderSourceError(ValueError):
    """招标来源文件无法校验或规范化。"""


def source_suffix(filename: str) -> str:
    suffix = Path(filename.replace("\\", "/").rsplit("/", 1)[-1]).suffix.lower()
    if suffix not in SUPPORTED_SOURCE_SUFFIXES:
        supported = ", ".join(sorted(SUPPORTED_SOURCE_SUFFIXES))
        raise TenderSourceError(f"暂不支持该招标文件格式，支持：{supported}")
    return suffix


def safe_source_filename(filename: str) -> str:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(
        character for character in basename
        if ord(character) >= 32 and ord(character) != 127
    ).strip()
    suffix = source_suffix(cleaned or "source.pdf")
    stem = Path(cleaned).stem or "source"
    return f"{stem[:190]}{suffix}"


def content_type_for(filename: str) -> str:
    return CONTENT_TYPES[source_suffix(filename)]


def _validate_image(path: Path) -> None:
    try:
        with Image.open(path) as image:
            image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise TenderSourceError("图片文件损坏或格式无法识别") from exc


def validate_source(path: Path, *, max_pages: int) -> int | None:
    """校验来源文件；PDF 返回页数，其他格式在规范化后确定页数。"""
    suffix = source_suffix(path.name)
    if not path.is_file() or path.stat().st_size == 0:
        raise TenderSourceError("招标文件为空或不存在")
    if suffix == ".pdf":
        try:
            return inspect_pdf(path, max_pages=max_pages)
        except TenderPdfError as exc:
            raise TenderSourceError(str(exc)) from exc
    if suffix == ".docx":
        try:
            Document(str(path))
        except Exception as exc:
            raise TenderSourceError("DOCX 文件结构无效") from exc
        return None
    if suffix == ".doc":
        with path.open("rb") as stream:
            if not stream.read(8).startswith(b"\xd0\xcf\x11\xe0"):
                raise TenderSourceError("DOC 文件头无效")
        return None
    _validate_image(path)
    return None


def _image_to_pdf(source: Path, target: Path) -> Path:
    try:
        with Image.open(source) as opened:
            frames: list[Image.Image] = []
            for frame_number in range(getattr(opened, "n_frames", 1)):
                opened.seek(frame_number)
                frames.append(ImageOps.exif_transpose(opened.convert("RGB")))
    except (UnidentifiedImageError, OSError) as exc:
        raise TenderSourceError("图片文件无法转换为解析页面") from exc
    if not frames:
        raise TenderSourceError("图片没有可解析的页面")
    target.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(target, "PDF", save_all=True, append_images=frames[1:], resolution=150.0)
    return target


def normalize_source(source: Path, target_pdf: Path) -> Path:
    """将 PDF、Word 或图片规范化为可渲染的 PDF。"""
    suffix = source_suffix(source.name)
    try:
        if suffix == ".pdf":
            shutil.copyfile(source, target_pdf)
        elif suffix in {".doc", ".docx"}:
            docx_path = target_pdf.with_suffix(".docx")
            if suffix == ".doc":
                doc_to_docx(source, docx_path)
            else:
                shutil.copyfile(source, docx_path)
            docx_to_pdf(docx_path, target_pdf)
        else:
            _image_to_pdf(source, target_pdf)
    except ConvertError as exc:
        raise TenderSourceError(str(exc)) from exc
    return target_pdf


__all__ = [
    "CONTENT_TYPES", "SUPPORTED_SOURCE_SUFFIXES", "TenderSourceError",
    "content_type_for", "normalize_source", "safe_source_filename", "source_suffix",
    "validate_source",
]
