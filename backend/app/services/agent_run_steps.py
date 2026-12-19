"""Agent Run 阶段文案与可回放步骤投影。"""
from __future__ import annotations

from app.models.agent_run import AgentRun
from app.models.store import ExecutionStepMeta

_STAGE_TITLES = {
    "llm_request": "理解任务",
    "read_blocks": "正在读取文档内容",
    "search_text": "正在检索文档位置",
    "read_formats": "正在分析文档格式",
    "locate_reference_section": "正在定位参考资料章节",
    "read_reference_section": "正在读取章节原文",
    "search_reference_text": "正在核对参考资料证据",
    "plan_invalid": "正在校正修改计划",
    "queued": "接收任务",
    "reading": "读取文档",
    "understanding": "提取要求",
    "retrieving": "检索知识库",
    "drafting": "编写章节",
    "verifying": "核验事实与引用",
    "assembling": "组装 Word",
    "done": "完成任务",
    "converting": "转换文档格式",
    "parsing": "解析并切片",
    "tagging": "标注知识标签",
    "manifest": "生成知识清单",
    "importing": "写入知识库",
    "indexing": "更新向量索引",
}


def stage_title(stage: str, default: str) -> str:
    return _STAGE_TITLES.get(stage, default)


def execution_steps(run: AgentRun) -> list[ExecutionStepMeta]:
    steps: list[ExecutionStepMeta] = []
    for event in run.events:
        if event.event != "status" or not event.stage:
            continue
        status = event.activity_status if event.activity_status in {"running", "completed", "failed"} else "completed"
        if steps and steps[-1].stage == event.stage:
            steps[-1] = steps[-1].model_copy(update={
                "detail": event.detail or steps[-1].detail,
                "status": status,
                "ts": event.ts,
            })
            continue
        if steps and steps[-1].status == "running":
            steps[-1] = steps[-1].model_copy(update={"status": "completed"})
        steps.append(ExecutionStepMeta(
            id=f"{event.stage}-{len(steps)}",
            stage=event.stage,
            title=stage_title(event.stage, "执行任务"),
            detail=event.detail,
            status=status,
            ts=event.ts,
        ))
    if run.status == "completed":
        steps = [
            step.model_copy(update={"status": "completed"}) if step.status == "running" else step
            for step in steps
        ]
    elif run.status in {"failed", "cancelled"} and steps and steps[-1].status == "running":
        steps[-1] = steps[-1].model_copy(update={"status": "failed"})
    return steps


__all__ = ["execution_steps", "stage_title"]
