"""招标文件分析领域服务。"""

from app.modules.tenders.services.analysis import build_analysis_snapshot
from app.modules.tenders.services.chapter_detection import detect_chapters
from app.modules.tenders.services.clause_extraction import extract_mandatory_clauses
from app.modules.tenders.services.fact_extraction import extract_tender_facts
from app.modules.tenders.services.pdf_parser import parse_pdf
from app.modules.tenders.services.source.normalizer import normalize_source

__all__ = [
    "build_analysis_snapshot",
    "detect_chapters",
    "extract_mandatory_clauses",
    "extract_tender_facts",
    "normalize_source", "parse_pdf",
]
