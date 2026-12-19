"""上传路由共享的小工具。"""
from __future__ import annotations

from pathlib import Path
from typing import Literal
from zipfile import BadZipFile, ZipFile

WordFileFormat = Literal["doc", "docx"]

_OLE_COMPOUND_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_DOCX_REQUIRED_PARTS = frozenset({
    "[Content_Types].xml",
    "_rels/.rels",
    "word/document.xml",
})


def fix_filename(name: str) -> str:
    """修复 multipart filename 被按 latin-1 误读导致的中文乱码。"""
    try:
        raw = name.encode("latin-1")
    except UnicodeEncodeError:
        return name
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return name


def detect_word_format(path: Path) -> WordFileFormat:
    with path.open("rb") as source:
        if source.read(8) == _OLE_COMPOUND_SIGNATURE:
            return "doc"
    try:
        with ZipFile(path) as package:
            missing_parts = _DOCX_REQUIRED_PARTS.difference(package.namelist())
    except BadZipFile as error:
        raise ValueError("文件内容不是有效的 Word 文档") from error
    if missing_parts:
        raise ValueError("DOCX 文件结构不完整")
    return "docx"
