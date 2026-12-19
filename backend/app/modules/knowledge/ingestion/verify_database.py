"""只读验收 PostgreSQL 中的知识切片和引用策略。"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


LOGGER_NAME = "docpilot.knowledge.verify_database"
EXPECTED_POLICIES = {
    "Q355B": "quote_required",
    "30年": "quote_required",
    "480日历天": "same_project_only",
}


class VerifyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    log_file: Path


class EvidenceRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    reuse_policy: str = Field(min_length=1)
    section_path: tuple[str, ...] = Field(min_length=1)
    locator: str = Field(min_length=1)
    normalized_text: str = Field(min_length=1)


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


async def verify_database() -> tuple[EvidenceRow, ...]:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("缺少 DATABASE_URL")
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            sources = await connection.execute(
                text(
                    "SELECT s.source_filename, s.status, s.chunk_count, "
                    "COUNT(c.chunk_id) AS actual_count "
                    "FROM knowledge_sources s "
                    "LEFT JOIN knowledge_chunks c ON c.source_id = s.id "
                    "GROUP BY s.id, s.source_filename, s.status, s.chunk_count "
                    "ORDER BY s.created_at"
                )
            )
            source_rows = sources.all()
            if not source_rows:
                raise ValueError("knowledge_sources 没有知识源")
            if not any(row.status == "ready" for row in source_rows):
                raise ValueError("没有任何 ready 状态的知识源")
            for row in source_rows:
                if row.chunk_count != row.actual_count:
                    raise ValueError(
                        f"{row.source_filename} 登记切片数与实际不符："
                        f"chunk_count={row.chunk_count} 实际={row.actual_count}"
                    )

            rows: list[EvidenceRow] = []
            for term, expected_policy in EXPECTED_POLICIES.items():
                result = await connection.execute(
                    text(
                        "SELECT chunk_id, reuse_policy, section_path, locator, "
                        "normalized_text FROM knowledge_chunks "
                        "WHERE normalized_text LIKE :pattern "
                        "ORDER BY element_start_index LIMIT 5"
                    ),
                    {"pattern": f"%{term}%"},
                )
                matches = tuple(EvidenceRow.model_validate(row._mapping) for row in result)
                if not matches:
                    raise ValueError(f"没有命中固定验收词：{term}")
                if not any(row.reuse_policy == expected_policy for row in matches):
                    raise ValueError(
                        f"{term} 未命中预期策略：{expected_policy}"
                    )
                rows.extend(matches)
            return tuple(rows)
    finally:
        await engine.dispose()


def parse_arguments() -> VerifyArguments:
    parser = argparse.ArgumentParser(description="只读验收知识库事实源")
    parser.add_argument("--log-file", type=Path, required=True)
    values = parser.parse_args()
    return VerifyArguments(log_file=values.log_file)


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(arguments.log_file)
    logger.info("开始只读验收 PostgreSQL 知识库")
    try:
        rows = asyncio.run(verify_database())
    except Exception:
        logger.exception("PostgreSQL 只读验收失败")
        return 1
    for row in rows:
        logger.info(
            "%s | %s | %s | %s",
            row.chunk_id,
            row.reuse_policy,
            " > ".join(row.section_path),
            row.locator,
        )
    print(json.dumps({"status": "passed", "evidence_count": len(rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
