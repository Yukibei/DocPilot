"""从参考资料中提取供文档规划器使用的纯文本。"""
from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader
from pydantic import BaseModel, Field

MAX_REFERENCE_CHARS = 10_000_000
TEXT_SUFFIXES = frozenset({
    ".txt", ".md", ".markdown", ".csv", ".json", ".yaml", ".yml", ".xml",
    ".html", ".htm", ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go",
    ".rs", ".cs", ".cpp", ".c", ".h", ".hpp", ".sql", ".sh", ".ps1",
})


class ReferenceTextError(ValueError):
    pass


class ReferenceExtraction(BaseModel):
    text: str
    source_complete: bool = True
    page_count: int | None = None
    missing_text_pages: list[int] = Field(default_factory=list)


def extract_reference_text(path: Path, suffix: str) -> ReferenceExtraction:
    normalized = suffix.lower()
    if normalized == ".pdf":
        return _extract_pdf(path)
    if normalized in TEXT_SUFFIXES:
        return _read_text(path)
    raise ReferenceTextError(f"不支持的参考资料格式：{suffix}")


def _extract_pdf(path: Path) -> ReferenceExtraction:
    reader = PdfReader(str(path))
    parts: list[str] = []
    size = 0
    missing_text_pages: list[int] = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            missing_text_pages.append(page_number)
        chunk = f"\n【PDF 第 {page_number} 页】\n{text}"
        parts.append(chunk)
        size += len(chunk)
        if size > MAX_REFERENCE_CHARS:
            raise ReferenceTextError(
                f"提取文本超过 {MAX_REFERENCE_CHARS} 字符安全上限，请拆分文件后重试"
            )
    result = "".join(parts).strip()
    if len(missing_text_pages) == len(reader.pages):
        raise ReferenceTextError("PDF 未提取到可用文字，可能需要 OCR")
    return ReferenceExtraction(
        text=result,
        source_complete=not missing_text_pages,
        page_count=len(reader.pages),
        missing_text_pages=missing_text_pages,
    )


def _read_text(path: Path) -> ReferenceExtraction:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(encoding).strip()
            if text:
                if len(text) > MAX_REFERENCE_CHARS:
                    raise ReferenceTextError(
                        f"文本超过 {MAX_REFERENCE_CHARS} 字符安全上限，请拆分文件后重试"
                    )
                return ReferenceExtraction(text=text)
        except UnicodeDecodeError:
            continue
    raise ReferenceTextError("文本编码无法识别")


__all__ = [
    "ReferenceExtraction", "ReferenceTextError", "TEXT_SUFFIXES",
    "extract_reference_text",
]
