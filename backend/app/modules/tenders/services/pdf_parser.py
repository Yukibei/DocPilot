"""PDF 文件到页级文本的基础设施适配器。"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.modules.tenders.domain.models import PageText, TextExtractionMethod


class TenderPdfError(ValueError):
    """源 PDF 无法安全解析。"""


@dataclass(frozen=True, slots=True)
class ParsedPdf:
    source_sha256: str
    pages: tuple[PageText, ...]
    ocr_pages: tuple[int, ...]
    ocr_required_pages: tuple[int, ...]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_header(path: Path) -> None:
    if not path.is_file():
        raise TenderPdfError("PDF 文件不存在")
    with path.open("rb") as stream:
        if not stream.read(5).startswith(b"%PDF-"):
            raise TenderPdfError("文件头不是有效 PDF")


def _open_reader(path: Path, max_pages: int) -> PdfReader:
    _validate_header(path)
    try:
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            raise TenderPdfError("暂不支持加密 PDF")
        if not reader.pages:
            raise TenderPdfError("PDF 不包含页面")
        if len(reader.pages) > max_pages:
            raise TenderPdfError(f"PDF 页数超过限制：{max_pages}")
        return reader
    except TenderPdfError:
        raise
    except (PdfReadError, OSError, ValueError) as exc:
        raise TenderPdfError("PDF 结构无效或解析失败") from exc


def inspect_pdf(path: Path, *, max_pages: int = 2_000) -> int:
    """验证 PDF 结构、加密状态和页数，不提取全文。"""
    return len(_open_reader(path, max_pages).pages)


PageProgressCallback = Callable[[int, int], None]
OcrPageCallback = Callable[[Path, int], tuple[str, float]]


def parse_pdf(
    path: Path,
    *,
    max_pages: int = 2_000,
    progress_callback: PageProgressCallback | None = None,
    ocr_callback: OcrPageCallback | None = None,
) -> ParsedPdf:
    """解析 PDF 文本层；无文本页面进入 OCR，失败页面保留待复核标记。"""
    try:
        reader = _open_reader(path, max_pages)
        pages: list[PageText] = []
        ocr_pages: list[int] = []
        ocr_required: list[int] = []
        total_pages = len(reader.pages)
        for page_number, pdf_page in enumerate(reader.pages, start=1):
            extracted = (pdf_page.extract_text() or "").replace("\r", "").strip()
            if extracted:
                method = TextExtractionMethod.PDF_TEXT
                confidence = 1.0
            else:
                ocr_text, ocr_confidence = (ocr_callback(path, page_number) if ocr_callback else ("", 0.0))
                if ocr_text:
                    extracted = ocr_text
                    method = TextExtractionMethod.OCR
                    confidence = ocr_confidence
                    ocr_pages.append(page_number)
                else:
                    method = TextExtractionMethod.OCR_REQUIRED
                    confidence = 0.0
                    ocr_required.append(page_number)
            pages.append(PageText(
                page_number=page_number,
                text=extracted,
                extraction_method=method,
                confidence=confidence,
            ))
            if progress_callback is not None:
                progress_callback(page_number, total_pages)
    except TenderPdfError:
        raise
    except (PdfReadError, OSError, ValueError) as exc:
        raise TenderPdfError("PDF 结构无效或解析失败") from exc
    return ParsedPdf(
        source_sha256=_sha256(path),
        pages=tuple(pages),
        ocr_pages=tuple(ocr_pages),
        ocr_required_pages=tuple(ocr_required),
    )


__all__ = [
    "OcrPageCallback", "PageProgressCallback",
    "ParsedPdf",
    "TenderPdfError",
    "inspect_pdf",
    "parse_pdf",
]
