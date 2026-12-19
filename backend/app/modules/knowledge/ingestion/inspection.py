"""DOCX 读取、清洗与切片管线的命令行检查入口。"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
from time import perf_counter
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.knowledge.ingestion.chunk_models import (
    ChunkedSourceDocument,
    ChunkingSummary,
)
from app.modules.knowledge.ingestion.chunking.service import chunk_cleaned_document
from app.modules.knowledge.ingestion.cleaner import (
    CleanedSourceDocument,
    CleaningSummary,
    clean_source_document,
)
from app.modules.knowledge.ingestion.models import (
    ParsedSourceDocument,
    SourceMediaKind,
    SourceParagraphBlock,
    SourceTableBlock,
)
from app.modules.knowledge.ingestion.source_reader import read_standard_docx


LOGGER_NAME = "docpilot.knowledge.inspect"


class InspectionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Path
    log_file: Path
    report_file: Path


class SourceInspectionReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    normalized_filename: str = Field(min_length=1)
    normalized_source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    body_element_count: int = Field(ge=0)
    paragraph_count: int = Field(ge=0)
    table_count: int = Field(ge=0)
    section_count: int = Field(ge=1)
    heading_count: int = Field(ge=0)
    top_level_headings: tuple[str, ...]
    navigation_block_count: int = Field(ge=0)
    blank_paragraph_count: int = Field(ge=0)
    nested_table_count: int = Field(ge=0)
    media_reference_count: int = Field(ge=0)
    needs_ocr_count: int = Field(ge=0)
    needs_visual_parse_count: int = Field(ge=0)
    cleaning: CleaningSummary
    chunking: ChunkingSummary
    read_elapsed_seconds: float = Field(ge=0)
    clean_elapsed_seconds: float = Field(ge=0)
    chunk_elapsed_seconds: float = Field(ge=0)
    total_elapsed_seconds: float = Field(ge=0)

    @model_validator(mode="after")
    def validate_pipeline_counts(self) -> Self:
        if self.needs_ocr_count > self.media_reference_count:
            raise ValueError("needs_ocr_count 不能超过媒体引用数")
        if self.needs_visual_parse_count > self.media_reference_count:
            raise ValueError("needs_visual_parse_count 不能超过媒体引用数")
        if self.cleaning.source_block_count != self.body_element_count:
            raise ValueError("清洗输入块数与结构读取块数不一致")
        if self.cleaning.retained_block_count != self.chunking.input_cleaned_block_count:
            raise ValueError("切片输入块数与清洗保留块数不一致")
        return self


def build_inspection_report(
    document: ParsedSourceDocument,
    cleaned_document: CleanedSourceDocument,
    chunked_document: ChunkedSourceDocument,
    read_elapsed_seconds: float,
    clean_elapsed_seconds: float,
    chunk_elapsed_seconds: float,
    total_elapsed_seconds: float,
) -> SourceInspectionReport:
    paragraphs = tuple(
        block for block in document.blocks if isinstance(block, SourceParagraphBlock)
    )
    tables = tuple(
        block for block in document.blocks if isinstance(block, SourceTableBlock)
    )
    headings = tuple(
        block
        for block in paragraphs
        if block.outline_level is not None and block.text.strip()
    )
    media_references = tuple(
        reference
        for block in document.blocks
        for reference in block.media_references
    )
    return SourceInspectionReport(
        normalized_filename=document.normalized_filename,
        normalized_source_sha256=document.normalized_source_sha256,
        body_element_count=document.body_element_count,
        paragraph_count=document.paragraph_count,
        table_count=document.table_count,
        section_count=document.section_count,
        heading_count=len(headings),
        top_level_headings=tuple(
            heading.text.strip() for heading in headings if heading.outline_level == 1
        ),
        navigation_block_count=sum(block.is_navigation for block in document.blocks),
        blank_paragraph_count=sum(not paragraph.text.strip() for paragraph in paragraphs),
        nested_table_count=sum(table.has_nested_tables for table in tables),
        media_reference_count=document.media_reference_count,
        needs_ocr_count=sum(
            reference.media_kind is SourceMediaKind.IMAGE
            for reference in media_references
        ),
        needs_visual_parse_count=sum(
            reference.media_kind is not SourceMediaKind.IMAGE
            for reference in media_references
        ),
        cleaning=cleaned_document.summary,
        chunking=chunked_document.summary,
        read_elapsed_seconds=round(read_elapsed_seconds, 3),
        clean_elapsed_seconds=round(clean_elapsed_seconds, 3),
        chunk_elapsed_seconds=round(chunk_elapsed_seconds, 3),
        total_elapsed_seconds=round(total_elapsed_seconds, 3),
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


def parse_arguments() -> InspectionArguments:
    parser = argparse.ArgumentParser(description="检查 DOCX 读取、清洗和切片管线")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--log-file", type=Path, required=True)
    parser.add_argument("--report-file", type=Path, required=True)
    arguments = parser.parse_args()
    return InspectionArguments(
        source=arguments.source,
        log_file=arguments.log_file,
        report_file=arguments.report_file,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(arguments.log_file)
    total_started_at = perf_counter()
    logger.info("开始读取标准 DOCX：%s", arguments.source)
    try:
        read_started_at = perf_counter()
        document = read_standard_docx(arguments.source)
        read_elapsed_seconds = perf_counter() - read_started_at
        logger.info(
            "结构读取完成：正文元素=%d，段落=%d，表格=%d，开始确定性清洗",
            document.body_element_count,
            document.paragraph_count,
            document.table_count,
        )

        clean_started_at = perf_counter()
        cleaned_document = clean_source_document(document)
        clean_elapsed_seconds = perf_counter() - clean_started_at
        logger.info(
            "清洗完成：保留块=%d，丢弃空段落=%d，导航块=%d，开始确定性切片",
            cleaned_document.summary.retained_block_count,
            cleaned_document.summary.dropped_blank_paragraph_count,
            cleaned_document.summary.navigation_block_count,
        )

        chunk_started_at = perf_counter()
        chunked_document = chunk_cleaned_document(cleaned_document)
        chunk_elapsed_seconds = perf_counter() - chunk_started_at
        logger.info(
            "切片完成：切片=%d，段落=%d，表格=%d，导航=%d，超长=%d",
            chunked_document.summary.chunk_count,
            chunked_document.summary.paragraph_chunk_count,
            chunked_document.summary.table_chunk_count,
            chunked_document.summary.navigation_chunk_count,
            chunked_document.summary.oversized_chunk_count,
        )

        report = build_inspection_report(
            document=document,
            cleaned_document=cleaned_document,
            chunked_document=chunked_document,
            read_elapsed_seconds=read_elapsed_seconds,
            clean_elapsed_seconds=clean_elapsed_seconds,
            chunk_elapsed_seconds=chunk_elapsed_seconds,
            total_elapsed_seconds=perf_counter() - total_started_at,
        )
        arguments.report_file.parent.mkdir(parents=True, exist_ok=True)
        arguments.report_file.write_text(
            report.model_dump_json(indent=2),
            encoding="utf-8",
        )
    except Exception:
        logger.exception("读取、清洗或切片检查失败")
        return 1

    logger.info(
        "检查完成：读取=%.3f秒，清洗=%.3f秒，切片=%.3f秒，总耗时=%.3f秒",
        report.read_elapsed_seconds,
        report.clean_elapsed_seconds,
        report.chunk_elapsed_seconds,
        report.total_elapsed_seconds,
    )
    logger.info("一级标题数=%d：%s", len(report.top_level_headings), " | ".join(report.top_level_headings))
    logger.info("检查报告已写入：%s", arguments.report_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
