"""为知识切片生成可解释、可过滤的确定性标签。"""
from __future__ import annotations

import argparse
import logging
import re
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.modules.knowledge.ingestion.chunk_models import (
    ChunkCandidate,
    ParagraphChunkCandidate,
    TableChunkCandidate,
)


LOGGER_NAME = "docpilot.knowledge.tagging"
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
RequirementKind = Literal["mandatory", "prohibited", "descriptive"]
CHUNK_ADAPTER = TypeAdapter(ChunkCandidate)
# 旧项目专属事实是最关键的一类：漏判会让原项目的事实被抄进新项目标书。
# 因此不能只认项目名，还要覆盖地名、参建单位、年份和具体岗位人员等实体。
PROJECT_TERMS = re.compile(
    r"地块|\d+[A-Z][-－]\d+|本工程|本项目|工程概况|总工期|日历天|建筑面积|"
    r"上海市|浦东新区|陆家嘴|张江|临港|外高桥|"
    r"[一-龥]{2,12}(?:集团|有限公司|股份公司|设计研究院|监理公司|咨询有限)|"
    r"(?:19|20)\d{2}\s*年|二[零〇][一-龥]{0,4}年|"
    r"项目经理|项目总工|技术负责人|生产经理|建造师|"
    r"中标|投标报价|合同金额"
)
RESOURCE_SECTION_TERMS = re.compile(r"组织机构|岗位职责|资源配置|劳动力配置|设备投入|设备配置|机械设备配置|施工机械|人员配置|项目经理")
RESOURCE_TEXT_TERMS = re.compile(r"拟投入|投入数量|配置数量|工种|人数|岗位名称|设备名称|机械名称|人员名单")
PROHIBITED_TERMS = re.compile(r"不得|禁止|严禁|不应|杜绝")
MANDATORY_TERMS = re.compile(r"必须|须知|应当|应符合|应按|应采用|应满足|应保证")
# 原先此处用 \d，任何含数字的段落都会归入「需原文引用」，导致该类占到六成以上、
# 标签失去区分度。改为只认真正构成技术依据的模式：规范号、材质牌号、数值带单位。
EVIDENCE_TERMS = re.compile(
    r"GB[/\s－-]?T?\s?\d|JGJ\s?\d|CECS\s?\d|ISO\s?\d|Q\d{3}[A-Z]?|"
    r"\d+(?:\.\d+)?\s*(?:mm|cm|m|km|MPa|kN|kg|t|吨|℃|°C|%|μm|倍|级|年|天|日|小时|h|遍|道)|"
    r"设计年限|耐火极限|强度等级|允许偏差|检验批|抽检比例|除锈等级|粗糙度"
)


class TaggingArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_snapshot: Path
    output: Path
    log_file: Path


class TaggedChunkRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = "1.0"
    chunk: ChunkCandidate
    content_role: ContentRole
    reuse_policy: ReusePolicy
    requirement_kind: RequirementKind
    section_path: tuple[str, ...] = Field(min_length=1)
    locator: str = Field(min_length=1)


class TaggingResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_snapshot: Path
    output: Path
    normalized_source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    record_count: int = Field(ge=0)
    output_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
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


def read_chunks(source_snapshot: Path) -> tuple[ChunkCandidate, ...]:
    chunks = tuple(
        CHUNK_ADAPTER.validate_json(line)
        for line in source_snapshot.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    if not chunks:
        raise ValueError("切片快照为空")
    source_hashes = {chunk.normalized_source_sha256 for chunk in chunks}
    if len(source_hashes) != 1:
        raise ValueError("切片快照包含多个标准化源文件")
    return chunks


def classify_chunk(chunk: ChunkCandidate) -> TaggedChunkRecord:
    text = chunk.normalized_text
    section_path = chunk.normalized_heading_path
    section_text = " > ".join(section_path)
    if chunk.is_navigation:
        role: ContentRole = "structure_only"
        policy: ReusePolicy = "structure_only"
    elif section_path[0] == "资信部分":
        role = "credential"
        policy = "credential_evidence"
    elif PROJECT_TERMS.search(text):
        role = "project_fact"
        policy = "same_project_only"
    elif RESOURCE_SECTION_TERMS.search(section_text) or RESOURCE_TEXT_TERMS.search(text):

        role = "resource"
        policy = "resource_commitment"
    elif isinstance(chunk, TableChunkCandidate) or EVIDENCE_TERMS.search(text):
        role = "requirement"
        policy = "quote_required"
    else:
        role = "method"
        policy = "adaptable_method"

    requirement_kind: RequirementKind
    if PROHIBITED_TERMS.search(text):
        requirement_kind = "prohibited"
    elif MANDATORY_TERMS.search(text):
        requirement_kind = "mandatory"
    else:
        requirement_kind = "descriptive"

    return TaggedChunkRecord(
        chunk=chunk,
        content_role=role,
        reuse_policy=policy,
        requirement_kind=requirement_kind,
        section_path=section_path,
        locator=_locator(chunk),
    )


def _locator(chunk: ChunkCandidate) -> str:
    if isinstance(chunk, ParagraphChunkCandidate):
        return f"paragraph:{chunk.paragraph_start}:{chunk.paragraph_end}"
    if isinstance(chunk, TableChunkCandidate):
        return f"table:{chunk.table_index}:{chunk.row_start}:{chunk.row_end}"
    raise TypeError(f"未知切片类型：{type(chunk)!r}")


def write_tagged_snapshot(arguments: TaggingArguments) -> TaggingResult:
    chunks = read_chunks(arguments.source_snapshot)
    records = tuple(classify_chunk(chunk) for chunk in chunks)
    lines = tuple(f"{record.model_dump_json()}\n" for record in records)
    payload = "".join(lines).encode("utf-8")
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_bytes(payload)
    return TaggingResult(
        source_snapshot=arguments.source_snapshot,
        output=arguments.output,
        normalized_source_sha256=chunks[0].normalized_source_sha256,
        record_count=len(records),
        output_sha256=sha256(payload).hexdigest(),
        byte_count=len(payload),
    )


def parse_arguments() -> TaggingArguments:
    parser = argparse.ArgumentParser(description="写入带标签的知识切片 JSONL")
    parser.add_argument("--source-snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log-file", type=Path, required=True)
    values = parser.parse_args()
    return TaggingArguments(
        source_snapshot=values.source_snapshot,
        output=values.output,
        log_file=values.log_file,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(arguments.log_file)
    logger.info("开始生成确定性标签：%s", arguments.source_snapshot)
    try:
        result = write_tagged_snapshot(arguments)
    except Exception:
        logger.exception("确定性标签生成失败")
        return 1
    logger.info(
        "标签完成：记录=%d，字节=%d，输出SHA-256=%s",
        result.record_count,
        result.byte_count,
        result.output_sha256,
    )
    logger.info("带标签快照已写入：%s", result.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
