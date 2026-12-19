"""图片资产路由：上传可插入 Word 的图片附件。"""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile

from app.models.api import fail, ok, require_api_key
from app.models.store import AssetBrief
from app.routers.upload_utils import fix_filename
from app.services.reference_text import (
    ReferenceTextError,
    TEXT_SUFFIXES,
    extract_reference_text,
)
from app.services.store import store

router = APIRouter(
    prefix="/api/sessions/{sid}/assets",
    tags=["assets"],
    dependencies=[Depends(require_api_key)],
)

ALLOWED_IMAGES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
ALLOWED_REFERENCES = frozenset({".pdf", *TEXT_SUFFIXES})


def _sess(sid: str):
    sess = store.get(sid)
    if not sess:
        raise fail(4001, "会话不存在", 404)
    return sess


@router.post("")
def upload_assets(sid: str, files: list[UploadFile] = File(...)):
    sess = _sess(sid)
    results: list[dict[str, object]] = []
    for uf in files:
        name = fix_filename(uf.filename or "image.png")
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_IMAGES:
            raise fail(1001, f"不支持的图片格式: {name}（仅支持 .png/.jpg/.jpeg）")
        asset = sess.add_asset(
            name=name,
            content_type=uf.content_type or ALLOWED_IMAGES[suffix],
            size=0,
            extension=suffix,
        )
        path = sess.asset_path(asset.asset_id)
        with path.open("wb") as f:
            shutil.copyfileobj(uf.file, f)
        size = path.stat().st_size
        asset.size = size
        sess.assets[asset.asset_id] = asset
        sess.persist()
        sess.add_activity(
            "image_ready",
            f"图片已读取：{name}",
            f"已保存 {size} 字节，可插入 Word 文档。",
        )
        results.append(AssetBrief.model_validate(asset.model_dump()).model_dump())
    return ok(results)


@router.post("/references")
def upload_references(sid: str, files: list[UploadFile] = File(...)):
    sess = _sess(sid)
    results: list[dict[str, object]] = []
    for upload in files:
        name = fix_filename(upload.filename or "reference.txt")
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_REFERENCES:
            raise fail(1001, f"不支持的参考资料格式：{name}")
        asset = sess.add_asset(
            name=name,
            content_type=upload.content_type or "application/octet-stream",
            size=0,
            extension=suffix,
            kind="reference",
        )
        path = sess.asset_path(asset.asset_id)
        with path.open("wb") as stream:
            shutil.copyfileobj(upload.file, stream)
        try:
            extraction = extract_reference_text(path, suffix)
        except ReferenceTextError as exc:
            path.unlink(missing_ok=True)
            sess.assets.pop(asset.asset_id, None)
            sess.persist()
            raise fail(1002, f"{name} 解析失败：{exc}")
        sess.reference_text_path(asset.asset_id).write_text(extraction.text, encoding="utf-8")
        asset.size = path.stat().st_size
        asset.text_chars = len(extraction.text)
        asset.extracted_text = ""
        asset.source_complete = extraction.source_complete
        asset.page_count = extraction.page_count
        asset.missing_text_pages = extraction.missing_text_pages
        sess.assets[asset.asset_id] = asset
        sess.add_activity(
            "reference_ready",
            f"参考资料已读取：{name}",
            f"已提取 {asset.text_chars} 个字符"
            + (
                f"；第 {', '.join(str(page) for page in asset.missing_text_pages[:12])} 页无文本层，需要 OCR。"
                if asset.missing_text_pages else "，可供 AI 检索和引用。"
            ),
        )
        results.append(AssetBrief(
            asset_id=asset.asset_id,
            kind=asset.kind,
            name=asset.name,
            content_type=asset.content_type,
            size=asset.size,
            text_chars=asset.text_chars,
            source_complete=asset.source_complete,
            page_count=asset.page_count,
            missing_text_pages=asset.missing_text_pages,
        ).model_dump())
    sess.persist()
    return ok(results)
