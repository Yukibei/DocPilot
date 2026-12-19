"""施工组织设计生成入口。"""
from docx.document import Document as DocumentType

from app.modules.tenders.generation.models import ProjectFacts
from app.modules.tenders.generation.technical.appendices import add_appendices
from app.modules.tenders.generation.technical.core import add_core_sections
from app.modules.tenders.generation.technical.management import add_management_sections


def add_technical_section(doc: DocumentType, facts: ProjectFacts) -> None:
    add_core_sections(doc, facts)
    add_management_sections(doc, facts)
    add_appendices(doc)


__all__ = ["add_technical_section"]
