"""招标来源文件的格式适配与 OCR 能力。"""

from app.modules.tenders.services.source.normalizer import (
    SUPPORTED_SOURCE_SUFFIXES,
    normalize_source,
    validate_source,
)
from app.modules.source_processing.ocr import render_pdf_page, recognize_image

__all__ = [
    "SUPPORTED_SOURCE_SUFFIXES",
    "normalize_source",
    "render_pdf_page",
    "recognize_image",
    "validate_source",
]
