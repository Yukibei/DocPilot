"""计划路由：确认（补参→精化→执行）、拒绝、查询。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.api import ConfirmRequest, PlanStepRollbackRequest, fail, ok, require_api_key
from app.models.plan import PlanRecord
from app.services import executor, planner
from app.services.execution.jobs import execution_jobs
from app.services.store import store

router = APIRouter(prefix="/api/sessions/{sid}/plans", tags=["plans"], dependencies=[Depends(require_api_key)])


def _get(sid: str, pid: str):
    sess = store.get(sid)
    if not sess:
        raise fail(4001, "会话不存在", 404)
    rec = sess.plans.get(pid)
    if not rec:
        raise fail(4001, "计划不存在", 404)
    return sess, rec


@router.get("/{pid}")
def get_plan(sid: str, pid: str):
    _, rec = _get(sid, pid)
    return ok(rec.model_dump())


@router.post("/{pid}/reject")
def reject(sid: str, pid: str):
    sess, rec = _get(sid, pid)
    rec.status = "rejected"
    sess.add_message("assistant", f"已放弃计划：{rec.plan.summary}", plan_id=pid)
    return ok({"plan_id": pid, "status": rec.status})


@router.post("/{pid}/rollback-step")
def rollback_step(sid: str, pid: str, body: PlanStepRollbackRequest):
    sess, rec = _get(sid, pid)
    with sess.lock:
        try:
            result = executor.rollback_to_checkpoint(sess, rec, body.before_op_index)
        except executor.ExecuteError as exc:
            raise fail(3001, f"撤回失败: {exc}", 500)
    note = "；".join(
        f"{sess.files[a.file_id].name} → v{a.new_version}"
        for a in result.affected_files
    )
    sess.add_message(
        "assistant",
        f"已撤回到计划 {pid} 的操作#{body.before_op_index + 1} 之前。\n生成新版本：{note}",
        plan_id=pid,
    )
    return ok({
        "rolled_back": True,
        "plan_id": pid,
        "before_op_index": body.before_op_index,
        "affected_files": [a.model_dump() for a in result.affected_files],
    })


@router.post("/{pid}/confirm")
def confirm(sid: str, pid: str, body: ConfirmRequest):
    sess, rec = _get(sid, pid)
    with sess.lock:
        if rec.status != "draft":
            raise fail(4002, f"计划状态为 {rec.status}，不能执行")
        target = rec
        # 有缺参：先校验必填，再让 LLM 精化为最终计划
        if rec.plan.missing_info:
            missing_required = [
                mi.key for mi in rec.plan.missing_info
                if mi.required and not (body.answers.get(mi.key) or "").strip()
            ]
            if missing_required:
                raise fail(4003, f"以下必填信息未提供: {', '.join(missing_required)}")

            refined = None
            refuse_text = ""
            for ev in planner.run_refine(sess, rec, body.answers):
                if ev["event"] == "plan":
                    refined = ev["data"]
                elif ev["event"] == "final_text":
                    refuse_text = ev["data"].get("text", "")
                elif ev["event"] == "error":
                    raise fail(2002, f"计划精化失败: {ev['data']['message']}", 500)
            if refined is None:
                # LLM 未产出可执行计划，转为继续对话
                if refuse_text:
                    sess.add_message("assistant", refuse_text)
                return ok({"executed": False, "need_chat": True, "assistant_text": refuse_text})

            new_rec = sess.plans[refined["plan_id"]]
            rec.status = "rejected"  # 原草案作废，被精化版取代
            if new_rec.plan.missing_info:
                sess.persist()
                return ok({
                    "executed": False,
                    "need_more": True,
                    "plan_id": new_rec.plan_id,
                    "plan": new_rec.plan.model_dump(),
                })
            target = new_rec

        # 逐条接受/拒绝：裁剪为选中的操作子集（缺参精化后下标失效，忽略 selected_ops）
        skipped_note = ""
        sel = body.selected_ops
        if sel is not None and target is rec:
            total = len(target.plan.operations)
            picked = sorted(set(sel))
            if any(i < 0 or i >= total for i in picked):
                raise fail(4003, f"selected_ops 下标越界（共 {total} 项操作）")
            if not picked:
                raise fail(4003, "selected_ops 为空：至少选择一项，或调用 reject 放弃计划")
            if len(picked) < total:
                sub_plan = target.plan.model_copy(deep=True)
                sub_plan.operations = [target.plan.operations[i] for i in picked]
                sub_plan.summary = f"{target.plan.summary}（执行 {len(picked)}/{total} 项）"
                sub_rec = PlanRecord(plan_id=f"{target.plan_id}_sel", plan=sub_plan)
                sess.add_plan(sub_rec)
                rec.status = "rejected"  # 原整计划关闭：执行后块索引漂移，剩余项不可再直接执行
                skipped = "、#".join(
                    str(i + 1) for i in range(total) if i not in picked
                )
                skipped_note = f"\n已按你的选择跳过操作 #{skipped}（如仍需要请重新对话描述）"
                target = sub_rec

        if body.async_mode:
            sess.add_activity("execution_queued", "修改任务已进入后台队列", target.plan.summary, "running")
            job = execution_jobs.submit(sess, target, skipped_note, body.execution_mode)
            return ok({
                "executed": False,
                "queued": True,
                "job_id": job.job_id,
                "plan_id": target.plan_id,
                "execution_mode": body.execution_mode,
            })

        try:
            result = executor.execute_plan(sess, target, body.execution_mode)
        except executor.ExecuteError as exc:
            target.error = str(exc)
            sess.add_activity("execution_failed", "文档修改执行失败", str(exc), "failed")
            sess.add_message(
                "assistant",
                f"[执行失败] {exc}（文档未被修改，已保持原版本）",
                plan_id=target.plan_id,
            )
            raise fail(3001, f"执行失败: {exc}", 500)
        except Exception as exc:
            target.error = str(exc)
            sess.add_activity("execution_failed", "文档修改执行异常", str(exc), "failed")
            raise fail(3001, f"执行异常: {exc}", 500)

    note = "；".join(
        f"{sess.files[a.file_id].name} → v{a.new_version}"
        for a in result.affected_files
    )
    warn = ("\n注意：" + "；".join(result.warnings)) if result.warnings else ""
    sess.add_message(
        "assistant", f"✅ 已执行：{target.plan.summary}\n生成新版本：{note}{warn}{skipped_note}",
        plan_id=target.plan_id,
    )
    sess.add_activity("execution_completed", "文档版本已生成", note)
    return ok({
        "executed": True,
        "plan_id": target.plan_id,
        "execution_mode": body.execution_mode,
        "affected_files": [a.model_dump() for a in result.affected_files],
        "warnings": result.warnings,
    })
