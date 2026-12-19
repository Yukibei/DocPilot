"""招标后台任务执行入口。"""

from app.modules.tenders.execution.generation import execute_tender_generation

__all__ = ["execute_tender_generation"]
