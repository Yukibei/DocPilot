"""Word 文档格式归一。

入库流水线与招标解析都需要「拿到一个标准 OOXML 文件」，
转换逻辑只能有一份，否则两条路径会出现不一致的格式支持范围。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from docx import Document
from docx.shared import Inches
from PIL import Image

from app.config import settings


OOXML_MAGIC = b"PK\x03\x04"
LEGACY_DOC_MAGIC = b"\xd0\xcf\x11\xe0"
CONVERT_TIMEOUT_SECONDS = 600
WORD_SUFFIXES = frozenset({".doc", ".docx"})


def detect_format(path: Path) -> str:
    """按文件头判断真实格式：本项目的样本存在后缀是 .docx、实为旧版 .doc 的情况。"""
    with path.open("rb") as stream:
        header = stream.read(4)
    if header.startswith(OOXML_MAGIC):
        return "docx"
    if header.startswith(LEGACY_DOC_MAGIC):
        return "doc"
    try:
        with Image.open(path) as image:
            image.verify()
        return "image"
    except (OSError, SyntaxError):
        pass
    return "unknown"


def convert_to_docx(source: Path, workspace: Path) -> Path:
    """旧版二进制 .doc 转标准 OOXML，后续解析器只接受标准 docx。"""
    soffice = settings.soffice
    if not soffice or not Path(soffice).exists():
        raise ValueError("需要转换旧版 Word 文档，但未配置可用的 LibreOffice（SOFFICE_PATH）")
    workspace.mkdir(parents=True, exist_ok=True)
    conversion_root = workspace / "normalized"
    conversion_root.mkdir(parents=True, exist_ok=True)
    source_for_conversion = source
    if source.suffix.lower() != ".doc":
        source_for_conversion = conversion_root / f"{source.stem}.doc"
        if not source_for_conversion.exists():
            try:
                source_for_conversion.hardlink_to(source.resolve())
            except OSError:
                shutil.copyfile(source, source_for_conversion)
    converted = conversion_root / f"{source.stem}.docx"
    converted.unlink(missing_ok=True)
    completed = subprocess.run(
        [
            soffice,
            "--headless",
            "--convert-to",
            "docx",
            "--outdir",
            str(conversion_root),
            str(source_for_conversion),
        ],
        capture_output=True,
        timeout=CONVERT_TIMEOUT_SECONDS,
        check=False,
    )
    if not converted.exists():
        detail = (completed.stderr or completed.stdout).decode("utf-8", errors="replace")[:300]
        raise ValueError(f"LibreOffice 转换失败：{detail}")
    if detect_format(converted) != "docx":
        raise ValueError("LibreOffice 转换结果不是有效的 OOXML 文档")
    return converted


def convert_image_to_docx(source: Path, workspace: Path) -> Path:
    """把单张图片归一为带来源标题的 DOCX，复用同一媒体入库管线。"""
    conversion_root = workspace / "normalized"
    conversion_root.mkdir(parents=True, exist_ok=True)
    normalized_image = conversion_root / f"{source.stem}.png"
    with Image.open(source) as image:
        image.seek(0)
        rendered = image.convert("RGBA")
        background = Image.new("RGBA", rendered.size, "white")
        background.alpha_composite(rendered)
        background.convert("RGB").save(normalized_image, format="PNG")
    converted = conversion_root / f"{source.stem}.docx"
    document = Document()
    document.add_heading(f"图片文档：{source.name}", level=1)
    document.add_paragraph(f"来源文件：{source.name}")
    document.add_picture(str(normalized_image), width=Inches(6.5))
    document.save(converted)
    return converted


def ensure_standard_docx(source: Path, workspace: Path) -> Path:
    """返回可直接交给 python-docx 的标准文件路径，必要时先转换。"""
    file_format = detect_format(source)
    if file_format == "docx":
        return source
    if file_format == "doc":
        return convert_to_docx(source, workspace)
    if file_format == "image":
        return convert_image_to_docx(source, workspace)
    raise ValueError("无法识别的文档格式，仅支持 Word 或图片文档")
