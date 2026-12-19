"""编辑器 Agent 可调用的跨模块文档工作流。"""

from app.services.agent_workflows.models import WorkflowKind, WorkflowResult
from app.services.agent_workflows.routing import detect_workflow
from app.services.agent_workflows.service import execute_workflow

__all__ = ["WorkflowKind", "WorkflowResult", "detect_workflow", "execute_workflow"]
