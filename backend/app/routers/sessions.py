"""会话路由。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.api import fail, ok, require_api_key
from app.services.store import store

router = APIRouter(prefix="/api/sessions", tags=["sessions"], dependencies=[Depends(require_api_key)])


@router.post("")
def create_session():
    sess = store.create_session()
    return ok({"session_id": sess.session_id})


@router.get("")
def list_sessions():
    return ok([s.model_dump() for s in store.list_sessions()])


@router.get("/{sid}")
def get_session(sid: str):
    sess = store.get(sid)
    if not sess:
        raise fail(4001, "会话不存在", 404)
    return ok(sess.brief())


@router.get("/{sid}/messages")
def get_messages(sid: str):
    sess = store.get(sid)
    if not sess:
        raise fail(4001, "会话不存在", 404)
    msgs = []
    for m in sess.messages:
        item = m.model_dump()
        if m.plan_id and m.plan_id in sess.plans:
            rec = sess.plans[m.plan_id]
            item["plan"] = rec.plan.model_dump()
            item["plan_status"] = rec.status
        msgs.append(item)
    return ok(msgs)


@router.get("/{sid}/activities")
def get_activities(sid: str):
    sess = store.get(sid)
    if not sess:
        raise fail(4001, "会话不存在", 404)
    return ok([item.model_dump() for item in sess.activities[-300:]])


@router.delete("/{sid}")
def drop_session(sid: str):
    if not store.drop(sid):
        raise fail(4001, "会话不存在", 404)
    return ok()
