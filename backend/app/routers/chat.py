"""对话路由：SSE 流式。"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.models.api import ChatRequest, fail, require_api_key
from app.services import planner
from app.services.agent_run_steps import stage_title
from app.services.llm import MODEL_SERVICE_UNAVAILABLE
from app.services.planning.fast_paths import fast_image_doc_end_plan
from app.services.store import store

router = APIRouter(prefix="/api/sessions/{sid}", tags=["chat"], dependencies=[Depends(require_api_key)])
_LOG = logging.getLogger(__name__)

def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _message_for_planner(message: str, sess, asset_ids: list[str]) -> str:
    if not asset_ids:
        return message
    lines: list[str] = []
    for asset_id in asset_ids:
        asset = sess.assets.get(asset_id)
        if asset is None:
            raise ValueError(f"附件不存在: {asset_id}")
        label = "图片" if asset.kind == "image" else "参考资料"
        lines.append(f"- [{label}] {asset.name}: asset_id={asset.asset_id}")
    return f"{message}\n\n【本轮上传附件】\n" + "\n".join(lines)


@router.post("/chat")
def chat(sid: str, body: ChatRequest):
    sess = store.get(sid)
    if not sess:
        raise fail(4001, "会话不存在", 404)
    if not sess.files:
        raise fail(1001, "请先上传文件再对话")
    try:
        planner_message = _message_for_planner(body.message, sess, body.asset_ids)
    except ValueError as exc:
        raise fail(1001, str(exc))

    def gen():
        sess.add_message("user", body.message)
        sess.add_activity("request_received", "已收到文档修改要求", body.message[:500])
        sess.add_activity(
            "llm_request",
            stage_title("llm_request", "正在分析文档要求"),
            "正在结合当前文档、参考资料和历史对话生成可执行方案。",
            "running",
        )
        yield _sse("status", {"stage": "llm_request", "detail": "正在连接文档模型并分析要求"})
        assistant_saved = False
        try:
            fast_record = fast_image_doc_end_plan(sess, body)
            if fast_record is not None:
                sess.add_plan(fast_record)
                text = fast_record.plan.summary
                sess.add_message("assistant", text, plan_id=fast_record.plan_id)
                assistant_saved = True
                yield _sse("status", {"stage": "fast_plan", "detail": "已生成图片插入快路径计划"})
                yield _sse("plan", {
                    "plan_id": fast_record.plan_id,
                    "plan": fast_record.plan.model_dump(),
                    "assistant_text": text,
                })
                yield _sse("done", {})
                return
            for ev in planner.run_planner(sess, planner_message, body.context_file_ids):
                name, data = ev["event"], ev["data"]
                if name == "status":
                    stage = data.get("stage", "working")
                    sess.add_activity(
                        stage,
                        stage_title(stage, "正在处理文档任务"),
                        data.get("detail", "已完成一个可验证的文档处理步骤。"),
                        data.get("status", "completed"),
                    )
                if name == "final_text":
                    if data.get("text"):
                        sess.add_message("assistant", data["text"])
                        assistant_saved = True
                    yield _sse("final_text", data)
                elif name == "plan":
                    sess.add_activity("plan_ready", "修改计划已生成", data["plan"].get("summary", "等待确认"))
                    text = data.get("assistant_text") or data["plan"]["summary"]
                    sess.add_message("assistant", text, plan_id=data["plan_id"])
                    assistant_saved = True
                    yield _sse("plan", data)
                elif name == "error":
                    sess.add_activity("failed", "文档处理遇到问题", data["message"], "failed")
                    sess.add_message("assistant", f"[错误] {data['message']}")
                    assistant_saved = True
                    yield _sse("error", data)
                else:
                    yield _sse(name, data)
        except Exception as exc:  # 兜底：任何未捕获异常都以 SSE error 事件送达前端
            _LOG.exception("文档对话任务异常 sid=%s", sid)
            if not assistant_saved:
                sess.add_message("assistant", f"[错误] {MODEL_SERVICE_UNAVAILABLE}")
            sess.add_activity("failed", "文档任务执行中断", MODEL_SERVICE_UNAVAILABLE, "failed")
            yield _sse("error", {"message": MODEL_SERVICE_UNAVAILABLE})
        yield _sse("done", {})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
