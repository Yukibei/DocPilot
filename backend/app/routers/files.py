"""文件路由：上传（.doc 自动转换）、结构、内容/预览、下载、版本。"""
from __future__ import annotations

import shutil
import urllib.parse
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, UploadFile, File
from fastapi.responses import FileResponse
from docx import Document

from app.models.api import (
    RollbackRequest,
    TemplateBatchRequest,
    TemplateDetectRequest,
    TemplateFillRequest,
    fail,
    ok,
    require_api_key,
)
from app.routers.upload_utils import detect_word_format, fix_filename
from app.services import template_fill
from app.services import converter, diff as diff_service
from app.services.store import store

router = APIRouter(prefix="/api/sessions/{sid}/files", tags=["files"], dependencies=[Depends(require_api_key)])
template_router = APIRouter(prefix="/api/sessions/{sid}/template", tags=["template"], dependencies=[Depends(require_api_key)])

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ZIP_MIME = "application/zip"
ALLOWED = {".doc", ".docx"}


def _sess(sid: str):
    sess = store.get(sid)
    if not sess:
        raise fail(4001, "会话不存在", 404)
    return sess


def _entry(sid: str, fid: str):
    sess = _sess(sid)
    if fid not in sess.files:
        raise fail(4001, "文件不存在", 404)
    return sess, sess.files[fid]


def _docx_version(entry, version: int | None) -> tuple[int, Path]:
    v = version or entry.current_version
    path = entry.docx_path(v)
    if not path.exists():
        raise fail(4001, f"版本 v{v} 不存在", 404)
    return v, path


def _zip_name(name: str | None, default_stem: str) -> str:
    raw = (name or f"{default_stem}.zip").strip() or f"{default_stem}.zip"
    stem = Path(raw).stem or default_stem
    return f"{stem}.zip"


@router.post("/create")
def create_blank(sid: str, name: str = "未命名文档.docx"):
    sess = _sess(sid)
    safe_name = fix_filename(name.strip() or "未命名文档.docx")
    if not safe_name.lower().endswith(".docx"):
        safe_name = f"{Path(safe_name).stem}.docx"
    entry = sess.add_file(safe_name)
    Document().save(entry.docx_path(1))
    entry.add_version("新建空白文档")
    sess.add_activity("document_created", f"已创建文档：{safe_name}", "空白 DOCX 已准备就绪。")
    return ok(entry.brief())


def _raise_template_error(exc: template_fill.TemplateFillError) -> None:
    msg = str(exc)
    if "未检测到可填充字段" in msg:
        raise fail(1001, msg)
    raise fail(3001, msg, 500)


@router.post("")
def upload(sid: str, files: list[UploadFile] = File(...)):
    sess = _sess(sid)
    results = []
    for uf in files:
        name = fix_filename(uf.filename or "unnamed.docx")
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED:
            raise fail(1001, f"不支持的文件格式: {name}（仅支持 .doc/.docx）")
        entry = sess.add_file(name)
        incoming = entry.root / "original.upload"
        with incoming.open("wb") as f:
            shutil.copyfileobj(uf.file, f)
        try:
            source_format = detect_word_format(incoming)
        except ValueError as exc:
            shutil.rmtree(entry.root, ignore_errors=True)
            sess.remove_file(entry.file_id)
            raise fail(1001, f"{name} 格式检查失败: {exc}")
        original = entry.root / f"original.{source_format}"
        incoming.replace(original)
        v1 = entry.root / "v1.docx"
        if source_format == "doc":
            try:
                converter.doc_to_docx(original, v1)
            except converter.ConvertError as exc:
                shutil.rmtree(entry.root, ignore_errors=True)
                sess.remove_file(entry.file_id)
                raise fail(1002, f"{name} 转换失败: {exc}")
        else:
            shutil.copyfile(original, v1)
        entry.add_version("初始导入")
        detail = (
            "已识别旧版 Word 格式，转换为标准 DOCX 并建立版本 v1。"
            if source_format == "doc"
            else "标准 DOCX 已建立版本 v1。"
        )
        sess.add_activity("document_imported", f"已导入文档：{name}", detail)
        results.append(entry.brief())
    return ok(results)


@router.get("")
def list_files(sid: str):
    sess = _sess(sid)
    return ok([f.brief() for f in sess.files.values()])


@router.delete("/{fid}")
def delete_file(sid: str, fid: str):
    sess, entry = _entry(sid, fid)
    name = entry.name
    if entry.root.exists():
        shutil.rmtree(entry.root)
    sess.remove_file(fid)
    sess.add_activity("document_deleted", f"已删除文档：{name}", "文档及全部版本已永久删除。")
    return ok({"file_id": fid})


@router.get("/{fid}/structure")
def structure(sid: str, fid: str, version: int | None = None):
    sess, entry = _entry(sid, fid)
    v = version or entry.current_version
    if v not in entry.parse_cache:
        from app.services import parser as _parser

        if not entry.docx_path(v).exists():
            raise fail(4001, f"版本 v{v} 不存在", 404)
        entry.parse_cache[v] = _parser.parse_document(
            str(entry.docx_path(v)), fid, entry.name
        )
    return ok(entry.parse_cache[v])


@router.get("/{fid}/content")
def content(sid: str, fid: str, version: int | None = None, format: str = "docx"):
    _, entry = _entry(sid, fid)
    v = version or entry.current_version
    docx = entry.docx_path(v)
    if not docx.exists():
        raise fail(4001, f"版本 v{v} 不存在", 404)
    if format == "pdf":
        pdf = entry.pdf_path(v)
        if not pdf.exists():
            try:
                converter.docx_to_pdf(docx, pdf)
            except converter.ConvertError as exc:
                raise fail(1002, f"PDF 转换失败: {exc}", 500)
        return FileResponse(pdf, media_type="application/pdf")
    return FileResponse(docx, media_type=DOCX_MIME)


@router.get("/{fid}/download")
def download(sid: str, fid: str, version: int | None = None):
    _, entry = _entry(sid, fid)
    v = version or entry.current_version
    docx = entry.docx_path(v)
    if not docx.exists():
        raise fail(4001, f"版本 v{v} 不存在", 404)
    base = Path(entry.name).stem
    out_name = f"{base}_v{v}.docx"
    quoted = urllib.parse.quote(out_name)
    return FileResponse(
        docx,
        media_type=DOCX_MIME,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"
        },
    )


@router.get("/{fid}/versions")
def versions(sid: str, fid: str):
    _, entry = _entry(sid, fid)
    return ok({
        "current_version": entry.current_version,
        "versions": [v.model_dump() for v in entry.versions],
    })


@router.get("/{fid}/diff")
def diff(sid: str, fid: str, old_version: int = 1, new_version: int = 2):
    """版本间文本级 diff：逐块比对，标注 added/removed/changed/unchanged。"""
    _, entry = _entry(sid, fid)
    for v in (old_version, new_version):
        if not entry.docx_path(v).exists():
            raise fail(4001, f"版本 v{v} 不存在", 404)
    cache_key = (old_version, new_version)
    if cache_key not in entry.diff_cache:
        entry.diff_cache[cache_key] = diff_service.build_version_diff(
            entry, fid, old_version, new_version
        )
    return ok(entry.diff_cache[cache_key])


@router.post("/{fid}/rollback")
def rollback(sid: str, fid: str, body: RollbackRequest):
    _, entry = _entry(sid, fid)
    to_v = body.to_version
    if not entry.docx_path(to_v).exists():
        raise fail(4001, f"版本 v{to_v} 不存在", 404)
    entry.set_current_version(to_v)
    return ok(entry.brief())


@template_router.post("/detect")
def detect_template(sid: str, body: TemplateDetectRequest):
    _, entry = _entry(sid, body.file_id)
    version, path = _docx_version(entry, body.version)
    result = template_fill.detect_template(path, entry.file_id, version)
    return ok(result.model_dump())


@template_router.post("/fill")
def fill_template(sid: str, body: TemplateFillRequest):
    sess, template_entry = _entry(sid, body.template_file_id)
    _, template_path = _docx_version(template_entry, body.version)
    default_stem = f"{Path(template_entry.name).stem}_填充"
    output_name = template_fill.make_docx_name(body.output_name, default_stem)
    output_entry = sess.add_file(output_name)
    try:
        engine = template_fill.render_template(
            template_path,
            output_entry.root / "v1.docx",
            body.data,
            body.engine,
        )
    except template_fill.TemplateFillError as exc:
        shutil.rmtree(output_entry.root, ignore_errors=True)
        sess.remove_file(output_entry.file_id)
        _raise_template_error(exc)
    output_entry.add_version(f"模板填充：{template_entry.name}")
    return ok({"engine": engine, "file": output_entry.brief()})


@template_router.post("/batch")
def batch_fill_template(sid: str, body: TemplateBatchRequest):
    sess, template_entry = _entry(sid, body.template_file_id)
    _, template_path = _docx_version(template_entry, body.version)
    default_stem = f"{Path(template_entry.name).stem}_批量"
    names = template_fill.unique_names(
        template_fill.make_docx_name(item.output_name, f"{default_stem}_{i}")
        for i, item in enumerate(body.rows, start=1)
    )
    rows = [(name, item.data) for name, item in zip(names, body.rows, strict=True)]
    zip_name = _zip_name(body.output_name, default_stem)
    zip_dir = sess.root / "template_batches"
    zip_path = zip_dir / f"{uuid.uuid4().hex[:10]}_{zip_name}"
    try:
        template_fill.build_batch_zip(template_path, zip_path, rows, body.engine)
    except template_fill.TemplateFillError as exc:
        if zip_path.exists():
            zip_path.unlink()
        _raise_template_error(exc)
    quoted = urllib.parse.quote(zip_name)
    return FileResponse(
        zip_path,
        media_type=ZIP_MIME,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"},
    )
