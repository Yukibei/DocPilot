"""招标 Word 生成公共接口。"""

from app.modules.tenders.generation.builder import (
    BID_FILENAME,
    CHAPTER3_FILENAME,
    MUST_FILENAME,
    build_all_documents,
)
from app.modules.tenders.generation.models import GenerationContext

__all__ = [
    "BID_FILENAME", "CHAPTER3_FILENAME", "MUST_FILENAME",
    "GenerationContext", "build_all_documents",
]
