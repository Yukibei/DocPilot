"""提取 DOCX 媒体并生成可入库的检索上下文。"""
from __future__ import annotations

import mimetypes
import posixpath
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from app.modules.knowledge.ingestion.models import (
    ParsedSourceDocument,
    SourceMediaKind,
    SourceMediaReference,
    SourceParagraphBlock,
    SourceTableBlock,
)
from app.infrastructure.storage.port import ObjectStorage
from app.modules.source_processing.ocr import recognize_image


@dataclass(frozen=True, slots=True)
class ExtractedMedia:
    media_id: str
    source_sha256: str
    element_index: int
    section_path: tuple[str, ...]
    locator: str
    relationship_id: str
    relationship_type: str
    target_name: str
    media_kind: str
    content_type: str | None
    content_sha256: str | None
    byte_size: int | None
    context_text: str
    extracted_text: str
    index_text: str
    ocr_confidence: float | None
    status: str
    local_path: Path | None
    object_key: str | None


def extract_document_media(
    source_path: Path,
    document: ParsedSourceDocument,
    workspace: Path,
) -> tuple[ExtractedMedia, ...]:
    media_root = workspace / "media"
    media_root.mkdir(parents=True, exist_ok=True)
    results: list[ExtractedMedia] = []
    with ZipFile(source_path) as package:
        for block in document.blocks:
            context = _block_context(block)
            for reference in block.media_references:
                results.append(
                    _extract_one(
                        package,
                        document.normalized_source_sha256,
                        block.element_index,
                        block.heading_path,
                        context,
                        reference,
                        media_root,
                    )
                )
    return tuple(results)


async def upload_extracted_media(
    storage: ObjectStorage,
    records: tuple[ExtractedMedia, ...],
) -> tuple[str, ...]:
    uploaded: list[str] = []
    try:
        for record in records:
            if record.local_path is None or record.object_key is None:
                continue
            if await storage.object_exists(record.object_key):
                continue
            await storage.upload_file(
                record.object_key,
                record.local_path,
                record.content_type or "application/octet-stream",
            )
            uploaded.append(record.object_key)
    except Exception:
        for object_key in uploaded:
            await storage.delete_object(object_key)
        raise
    return tuple(uploaded)


def _extract_one(
    package: ZipFile,
    source_sha256: str,
    element_index: int,
    section_path: tuple[str, ...],
    context: str,
    reference: SourceMediaReference,
    media_root: Path,
) -> ExtractedMedia:
    media_id = sha256(
        f"{source_sha256}:{element_index}:{reference.relationship_id}:{reference.target_name}".encode()
    ).hexdigest()
    locator = f"element:{element_index}/relationship:{reference.relationship_id}"
    index_text = _index_text(section_path, context, "")
    if reference.media_kind is SourceMediaKind.EXTERNAL_MEDIA:
        return _record(
            media_id, source_sha256, element_index, section_path, locator, reference,
            None, None, None, context, "", index_text, None, "unsupported", None,
        )

    member = _package_member(reference.target_name)
    if member not in package.namelist():
        return _record(
            media_id, source_sha256, element_index, section_path, locator, reference,
            None, None, None, context, "", index_text, None, "failed", None,
        )

    content = package.read(member)
    content_sha256 = sha256(content).hexdigest()
    suffix = Path(reference.target_name).suffix.lower() or _suffix(reference.content_type)
    local_path = media_root / f"{media_id}{suffix}"
    local_path.write_bytes(content)
    extracted_text = ""
    confidence: float | None = None
    if reference.media_kind is SourceMediaKind.IMAGE:
        try:
            extracted_text, confidence = recognize_image(local_path)
        except Exception:
            extracted_text, confidence = "", None
    index_text = _index_text(section_path, context, extracted_text)
    object_key = f"knowledge/{source_sha256}/media/{media_id}{suffix}"
    return _record(
        media_id, source_sha256, element_index, section_path, locator, reference,
        content_sha256, len(content), local_path, context, extracted_text,
        index_text, confidence, "ready", object_key,
    )


def _record(
    media_id: str,
    source_sha256: str,
    element_index: int,
    section_path: tuple[str, ...],
    locator: str,
    reference: SourceMediaReference,
    content_sha256: str | None,
    byte_size: int | None,
    local_path: Path | None,
    context_text: str,
    extracted_text: str,
    index_text: str,
    ocr_confidence: float | None,
    status: str,
    object_key: str | None,
) -> ExtractedMedia:
    return ExtractedMedia(
        media_id=media_id,
        source_sha256=source_sha256,
        element_index=element_index,
        section_path=section_path,
        locator=locator,
        relationship_id=reference.relationship_id,
        relationship_type=reference.relationship_type,
        target_name=reference.target_name,
        media_kind=reference.media_kind.value,
        content_type=reference.content_type,
        content_sha256=content_sha256,
        byte_size=byte_size,
        context_text=context_text,
        extracted_text=extracted_text,
        index_text=index_text,
        ocr_confidence=ocr_confidence,
        status=status,
        local_path=local_path,
        object_key=object_key,
    )


def _package_member(target_name: str) -> str:
    candidate = posixpath.normpath(posixpath.join("word", target_name.replace("\\", "/")))
    if candidate == "word" or not candidate.startswith("word/"):
        raise ValueError(f"DOCX 媒体目标越界：{target_name}")
    return candidate


def _block_context(block: object) -> str:
    if isinstance(block, SourceParagraphBlock):
        return block.text.strip()
    if isinstance(block, SourceTableBlock):
        return " | ".join(cell.strip() for row in block.rows for cell in row if cell.strip())
    raise TypeError(f"未知 DOCX 正文块：{type(block)!r}")


def _index_text(section_path: tuple[str, ...], context: str, extracted_text: str) -> str:
    parts = [*section_path, context, extracted_text]
    return "\n".join(part.strip() for part in parts if part.strip())[:4000]


def _suffix(content_type: str | None) -> str:
    return mimetypes.guess_extension(content_type or "") or ".bin"


__all__ = ["ExtractedMedia", "extract_document_media", "upload_extracted_media"]
