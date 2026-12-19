"""不依赖 LLM 的低歧义规划快路径。"""
from __future__ import annotations

import uuid

from app.models.api import ChatRequest
from app.models.plan import EditPlan, PlanRecord


def fast_image_doc_end_plan(sess, body: ChatRequest) -> PlanRecord | None:
    """低歧义图片插入快路径：绕过 LLM，只生成待确认计划。"""
    if not body.asset_ids:
        return None
    text = body.message.lower()
    wants_image = any(word in text for word in ("图片", "图像", "插图", "附件"))
    wants_insert = any(word in text for word in ("插入", "加入", "添加", "放入", "放到"))
    wants_end = any(word in text for word in ("文末", "末尾", "尾部", "最后", "结尾"))
    if not (wants_image and wants_insert and wants_end):
        return None

    target_fids = body.context_file_ids or list(sess.files)
    target_fids = [fid for fid in target_fids if fid in sess.files]
    if len(target_fids) != 1:
        return None

    operations = [
        {
            "op": "insert_image",
            "target": {"file_id": target_fids[0], "anchor": None, "position": "doc_end"},
            "asset_id": asset_id,
            "width_cm": 12.0,
            "caption": None,
        }
        for asset_id in body.asset_ids
    ]
    plan = EditPlan.model_validate({
        "summary": "把本轮上传的图片插入到目标 Word 文档末尾",
        "operations": operations,
        "missing_info": [],
        "risk_notes": "",
    })
    return PlanRecord(plan_id=f"p_{uuid.uuid4().hex[:10]}", plan=plan)
