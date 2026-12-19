"""生成知识源文件、切片和标签快照的可审计清单。"""
from __future__ import annotations

import argparse
import logging
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.modules.knowledge.ingestion.chunk_models import ChunkCandidate
from app.modules.knowledge.ingestion.tagging import TaggedChunkRecord


LOGGER_NAME = "docpilot.knowledge.manifest"
CHUNK_ADAPTER = TypeAdapter(ChunkCandidate)
TAGGED_ADAPTER = TypeAdapter(TaggedChunkRecord)
ContentRole = Literal[
    "structure_only",
    "project_fact",
    "requirement",
    "resource",
    "credential",
    "method",
]
ReusePolicy = Literal[
    "structure_only",
    "same_project_only",
    "quote_required",
    "resource_commitment",
    "credential_evidence",
    "adaptable_method",
]


class ManifestArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Path
    chunks: Path
    tagged: Path
    output: Path
    log_file: Path


class LabelCount(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1)
    count: int = Field(ge=0)


class KnowledgeManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    normalized_filename: str = Field(min_length=1)
    normalized_source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    chunk_snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    tagged_snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    chunk_count: int = Field(ge=0)
    tagged_count: int = Field(ge=0)
    role_counts: tuple[LabelCount, ...]
    reuse_policy_counts: tuple[LabelCount, ...]


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_chunks(path: Path) -> tuple[ChunkCandidate, ...]:
    chunks = tuple(
        CHUNK_ADAPTER.validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    if not chunks:
        raise ValueError("原始切片快照为空")
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise ValueError("原始切片快照包含重复 chunk_id")
    return chunks


def read_tagged(path: Path) -> tuple[TaggedChunkRecord, ...]:
    records = tuple(
        TAGGED_ADAPTER.validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    if not records:
        raise ValueError("带标签快照为空")
    if len({record.chunk.chunk_id for record in records}) != len(records):
        raise ValueError("带标签快照包含重复 chunk_id")
    return records


def build_manifest(arguments: ManifestArguments) -> KnowledgeManifest:
    chunks = read_chunks(arguments.chunks)
    records = read_tagged(arguments.tagged)
    chunk_ids = {chunk.chunk_id for chunk in chunks}
    tagged_ids = {record.chunk.chunk_id for record in records}
    if chunk_ids != tagged_ids:
        raise ValueError("原始切片和带标签快照的 chunk_id 集合不一致")
    source_hashes = {chunk.normalized_source_sha256 for chunk in chunks}
    tagged_source_hashes = {
        record.chunk.normalized_source_sha256 for record in records
    }
    if len(source_hashes) != 1 or source_hashes != tagged_source_hashes:
        raise ValueError("原始切片和标签快照的源文件哈希不一致")
    source_file_hash = file_sha256(arguments.source)
    normalized_source_sha256 = chunks[0].normalized_source_sha256
    if source_file_hash != normalized_source_sha256:
        raise ValueError("标准化 DOCX 哈希与切片快照哈希不一致")
    role_counts = Counter(record.content_role for record in records)
    policy_counts = Counter(record.reuse_policy for record in records)
    return KnowledgeManifest(
        normalized_filename=arguments.source.name,
        normalized_source_sha256=normalized_source_sha256,
        source_file_sha256=source_file_hash,
        chunk_snapshot_sha256=file_sha256(arguments.chunks),
        tagged_snapshot_sha256=file_sha256(arguments.tagged),
        chunk_count=len(chunks),
        tagged_count=len(records),
        role_counts=tuple(
            LabelCount(label=label, count=count)
            for label, count in sorted(role_counts.items())
        ),
        reuse_policy_counts=tuple(
            LabelCount(label=label, count=count)
            for label, count in sorted(policy_counts.items())
        ),
    )


def configure_logger(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in logger.handlers:
        handler.close()
    logger.handlers.clear()
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def parse_arguments() -> ManifestArguments:
    parser = argparse.ArgumentParser(description="生成知识源 Manifest")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--chunks", type=Path, required=True)
    parser.add_argument("--tagged", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log-file", type=Path, required=True)
    values = parser.parse_args()
    return ManifestArguments(
        source=values.source,
        chunks=values.chunks,
        tagged=values.tagged,
        output=values.output,
        log_file=values.log_file,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(arguments.log_file)
    logger.info("开始生成知识源 Manifest")
    try:
        manifest = build_manifest(arguments)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            manifest.model_dump_json(indent=2),
            encoding="utf-8",
        )
    except Exception:
        logger.exception("知识源 Manifest 生成失败")
        return 1
    logger.info(
        "Manifest 完成：切片=%d，标签=%d，源文件SHA-256=%s",
        manifest.chunk_count,
        manifest.tagged_count,
        manifest.source_file_sha256,
    )
    logger.info("Manifest 已写入：%s", arguments.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
