"""DOCX ZIP package 的安全读写工具。"""
from __future__ import annotations

import os
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from lxml import etree

CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


class PackageError(ValueError):
    """DOCX package 读写失败。"""


@dataclass(frozen=True)
class PartUpdate:
    name: str
    data: bytes


def read_part(docx_path: str | Path, part_name: str) -> bytes | None:
    """读取 ZIP part；不存在时返回 None。"""
    name = normalize_part_name(part_name)
    with zipfile.ZipFile(docx_path, "r") as zf:
        try:
            return zf.read(name)
        except KeyError:
            return None


def write_parts(docx_path: str | Path, updates: Iterable[PartUpdate]) -> None:
    """批量写入 ZIP part，使用临时文件替换，避免写坏原文档。"""
    path = Path(docx_path)
    normalized = {
        normalize_part_name(update.name): update.data
        for update in updates
    }
    if not normalized:
        return
    fd, tmp_name = tempfile.mkstemp(
        prefix=f"{path.stem}_",
        suffix=".docx",
        dir=str(path.parent),
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as dst:
            seen: set[str] = set()
            for info in src.infolist():
                if info.filename in seen or info.filename in normalized:
                    continue
                seen.add(info.filename)
                dst.writestr(info, src.read(info.filename))
            for name, data in normalized.items():
                dst.writestr(name, data)
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        finally:
            raise


def normalize_part_name(part_name: str) -> str:
    """统一 ZIP 内部 part 名称，拒绝路径穿越和绝对路径。"""
    cleaned = part_name.strip().replace("\\", "/").lstrip("/")
    if not cleaned or cleaned.startswith("../") or "/../" in cleaned:
        raise PackageError(f"非法 DOCX part 名称: {part_name}")
    if cleaned.startswith("/") or ":" in cleaned:
        raise PackageError(f"非法 DOCX part 名称: {part_name}")
    return cleaned


def xml_bytes(root) -> bytes:
    return etree.tostring(
        root,
        xml_declaration=True,
        encoding="UTF-8",
        standalone="yes",
    )


def parse_xml_part(data: bytes | None, fallback_root) -> etree._Element:
    if data is None:
        return fallback_root
    return etree.fromstring(data)


def ensure_content_type_override(
    content_types_root,
    part_name: str,
    content_type: str,
) -> bool:
    """确保 [Content_Types].xml 中存在 Override，返回是否发生修改。"""
    part = "/" + normalize_part_name(part_name)
    ns = {"ct": CONTENT_TYPES_NS}
    for node in content_types_root.findall("ct:Override", ns):
        if node.get("PartName") == part:
            if node.get("ContentType") == content_type:
                return False
            node.set("ContentType", content_type)
            return True
    node = etree.SubElement(content_types_root, f"{{{CONTENT_TYPES_NS}}}Override")
    node.set("PartName", part)
    node.set("ContentType", content_type)
    return True


def ensure_document_relationship(
    rels_root,
    rel_type: str,
    target: str,
) -> bool:
    """确保 document.xml.rels 中存在指定关系，返回是否发生修改。"""
    ns = {"rel": RELS_NS}
    for node in rels_root.findall("rel:Relationship", ns):
        if node.get("Type") == rel_type and node.get("Target") == target:
            return False
    node = etree.SubElement(rels_root, f"{{{RELS_NS}}}Relationship")
    node.set("Id", _next_relationship_id(rels_root))
    node.set("Type", rel_type)
    node.set("Target", target)
    return True


def new_content_types_root():
    return etree.Element(f"{{{CONTENT_TYPES_NS}}}Types", nsmap={None: CONTENT_TYPES_NS})


def new_relationships_root():
    return etree.Element(f"{{{RELS_NS}}}Relationships", nsmap={None: RELS_NS})


def _next_relationship_id(rels_root) -> str:
    max_id = 0
    for node in rels_root.iter(f"{{{RELS_NS}}}Relationship"):
        raw = node.get("Id", "")
        if raw.startswith("rId") and raw[3:].isdigit():
            max_id = max(max_id, int(raw[3:]))
    return f"rId{max_id + 1}"
