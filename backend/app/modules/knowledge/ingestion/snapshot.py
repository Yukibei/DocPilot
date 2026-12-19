"""将标准化 DOCX 确定性切片写入可审计 JSONL 快照。"""
from __future__ import annotations

import argparse
import logging
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.ingestion.chunking.service import chunk_cleaned_document
from app.modules.knowledge.ingestion.cleaner import (
    CleanedSourceDocument,
    clean_source_document,
)
from app.modules.knowledge.ingestion.source_reader import read_standard_docx


LOGGER_NAME = "docpilot.knowledge.snapshot"


class SnapshotArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Path
    output: Path
    log_file: Path


class SnapshotResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Path
    output: Path
    normalized_source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    chunk_count: int = Field(ge=0)
    snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    byte_count: int = Field(ge=0)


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


def write_snapshot(
    arguments: SnapshotArguments,
    cleaned_document: CleanedSourceDocument | None = None,
) -> SnapshotResult:
    document = read_standard_docx(arguments.source) if cleaned_document is None else None
    if cleaned_document is None:
        assert document is not None
        cleaned_document = clean_source_document(document)
    normalized_source_sha256 = (
        document.normalized_source_sha256
        if document is not None
        else cleaned_document.normalized_source_sha256
    )
    chunked_document = chunk_cleaned_document(cleaned_document)
    lines = tuple(
        f"{chunk.model_dump_json(exclude_none=True)}\n"
        for chunk in chunked_document.chunks
    )
    payload = "".join(lines).encode("utf-8")
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_bytes(payload)
    return SnapshotResult(
        source=arguments.source,
        output=arguments.output,
        normalized_source_sha256=normalized_source_sha256,
        chunk_count=len(chunked_document.chunks),
        snapshot_sha256=sha256(payload).hexdigest(),
        byte_count=len(payload),
    )


def parse_arguments() -> SnapshotArguments:
    parser = argparse.ArgumentParser(description="写入 DOCX 切片 JSONL 快照")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log-file", type=Path, required=True)
    values = parser.parse_args()
    return SnapshotArguments(
        source=values.source,
        output=values.output,
        log_file=values.log_file,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(arguments.log_file)
    logger.info("开始生成切片快照：%s", arguments.source)
    try:
        result = write_snapshot(arguments)
    except Exception:
        logger.exception("切片快照生成失败")
        return 1
    logger.info(
        "快照完成：切片=%d，字节=%d，快照SHA-256=%s",
        result.chunk_count,
        result.byte_count,
        result.snapshot_sha256,
    )
    logger.info("快照已写入：%s", result.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
