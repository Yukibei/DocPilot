"""规划器工具调用与工具级缓存。"""
from __future__ import annotations

from typing import Callable

from pydantic import BaseModel, Field, ValidationError

from app.services import parser
from app.services.planning.blocks import blk_idx
from app.services.reference_sections import (
    locate_sections,
    read_section,
    search_reference,
    section_from_id,
)
from app.services.store import Session


def _cached_tool(entry, key: tuple[object, ...], producer: Callable[[], str]) -> str:
    cached = entry.tool_cache.get(key)
    if cached is not None:
        return cached
    result = producer()
    entry.tool_cache[key] = result
    return result


class ReferenceLocateArgs(BaseModel):
    asset_id: str
    heading: str


class ReferenceReadArgs(BaseModel):
    asset_id: str
    section_id: str
    cursor: int = Field(default=0, ge=0)
    max_chars: int = Field(default=12_000, ge=1_000, le=16_000)


class ReferenceSearchArgs(BaseModel):
    asset_id: str
    query: str


def run_tool(session: Session, name: str, args: dict[str, object]) -> str:
    if name == "locate_reference_section":
        try:
            request = ReferenceLocateArgs.model_validate(args)
        except ValidationError as exc:
            return f"错误：章节定位参数无效：{exc.errors()[:3]}"
        text = _reference_text(session, request.asset_id)
        if text is None:
            return f"错误：参考资料 {request.asset_id} 不存在"
        result = locate_sections(text, request.heading)
        return _json_result(result)

    if name == "read_reference_section":
        try:
            request = ReferenceReadArgs.model_validate(args)
        except ValidationError as exc:
            return f"错误：章节读取参数无效：{exc.errors()[:3]}"
        text = _reference_text(session, request.asset_id)
        if text is None:
            return f"错误：参考资料 {request.asset_id} 不存在"
        section = section_from_id(text, request.section_id)
        if section is None:
            return "错误：section_id 无效，请先调用 locate_reference_section"
        return read_section(
            text, section, request.cursor, request.max_chars
        ).model_dump_json()

    if name == "search_reference_text":
        try:
            request = ReferenceSearchArgs.model_validate(args)
        except ValidationError as exc:
            return f"错误：参考资料检索参数无效：{exc.errors()[:3]}"
        text = _reference_text(session, request.asset_id)
        if text is None:
            return f"错误：参考资料 {request.asset_id} 不存在"
        return _json_result(search_reference(text, request.query))

    if name == "read_blocks":
        fid = args["file_id"]
        if fid not in session.files:
            return f"错误：文件 {fid} 不存在"
        entry = session.files[fid]
        path = str(entry.docx_path())
        try:
            s, e = blk_idx(args["start"]), blk_idx(args["end"])
        except ValueError as exc:
            return f"错误：{exc}"
        if e - s > 120:
            e = s + 120
        key = ("read_blocks", entry.current_version, s, e)
        return _cached_tool(entry, key, lambda: parser.render_blocks_text(path, s, e))

    if name == "search_text":
        fid = args["file_id"]
        if fid not in session.files:
            return f"错误：文件 {fid} 不存在"
        entry = session.files[fid]
        query = str(args["query"])
        key = ("search_text", entry.current_version, query.strip().lower())
        return _cached_tool(
            entry, key, lambda: parser.search_blocks(str(entry.docx_path()), query)
        )

    if name == "read_formats":
        fid = args["file_id"]
        if fid not in session.files:
            return f"错误：文件 {fid} 不存在"
        entry = session.files[fid]
        key = ("read_formats", entry.current_version)
        return _cached_tool(
            entry, key, lambda: parser.read_formats(str(entry.docx_path()))
        )

    return f"错误：未知工具 {name}"


def _reference_text(session: Session, asset_id: str) -> str | None:
    asset = session.assets.get(asset_id)
    if asset is None or asset.kind != "reference":
        return None
    return session.read_reference_text(asset_id)


def _json_result(items: list[BaseModel]) -> str:
    return "[" + ",".join(item.model_dump_json() for item in items) + "]"
