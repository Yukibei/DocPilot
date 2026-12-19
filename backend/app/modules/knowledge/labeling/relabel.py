"""对已入库切片重新打标签，并把改判同步回 PostgreSQL 与 Qdrant。

标签规则一旦升级，旧数据必须能被重新标注，否则知识库里会长期并存两套判定口径。
分类规则直接复用 ingestion.tagging 的正则常量，保证规则只有一处定义。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from qdrant_client import QdrantClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.modules.knowledge.contracts import COLLECTION_NAME, QDRANT_URL
from app.modules.knowledge.indexing.vector_index import to_point_id
from app.modules.knowledge.ingestion.tagging import (
    EVIDENCE_TERMS,
    MANDATORY_TERMS,
    PROHIBITED_TERMS,
    PROJECT_TERMS,
    RESOURCE_SECTION_TERMS,
    RESOURCE_TEXT_TERMS,
)
from app.modules.knowledge.labeling.reviewer import ReviewCandidate, review_candidates
from app.modules.knowledge.logging_setup import configure_logger


LOGGER_NAME = "docpilot.knowledge.relabel"
REUSABLE_POLICIES = ("adaptable_method", "quote_required")

LOAD_QUERY = (
    "SELECT chunk_id, normalized_text, section_path, block_type, is_navigation, "
    "content_role, reuse_policy, requirement_kind FROM knowledge_chunks"
)
UPDATE_QUERY = (
    "UPDATE knowledge_chunks SET content_role = :role, reuse_policy = :policy, "
    "requirement_kind = :kind WHERE chunk_id = :chunk_id"
)


class RelabelArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    log_file: Path
    qdrant_url: str = Field(min_length=1)
    review: bool = True


class RelabelReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    total: int = Field(ge=0)
    rule_changed: int = Field(ge=0)
    reviewed: int = Field(ge=0)
    review_downgraded: int = Field(ge=0)
    policy_distribution: dict[str, int]


def classify(text_value: str, section_path: list[str], is_navigation: bool, is_table: bool):
    """与入库时同一套判定口径，只是输入来自数据库行而非切片对象。"""
    section_text = " > ".join(section_path)
    if is_navigation:
        role, policy = "structure_only", "structure_only"
    elif section_path and section_path[0] == "资信部分":
        role, policy = "credential", "credential_evidence"
    elif PROJECT_TERMS.search(text_value):
        role, policy = "project_fact", "same_project_only"
    elif RESOURCE_SECTION_TERMS.search(section_text) or RESOURCE_TEXT_TERMS.search(text_value):
        role, policy = "resource", "resource_commitment"
    elif is_table or EVIDENCE_TERMS.search(text_value):
        role, policy = "requirement", "quote_required"
    else:
        role, policy = "method", "adaptable_method"

    if PROHIBITED_TERMS.search(text_value):
        kind = "prohibited"
    elif MANDATORY_TERMS.search(text_value):
        kind = "mandatory"
    else:
        kind = "descriptive"
    return role, policy, kind


async def relabel(arguments: RelabelArguments, logger: logging.Logger) -> RelabelReport:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("缺少 DATABASE_URL")
    engine = create_async_engine(database_url, pool_pre_ping=True)

    try:
        async with engine.connect() as connection:
            rows = (await connection.execute(text(LOAD_QUERY))).all()
        logger.info("载入切片 %d 条，开始按新规则重判", len(rows))

        updates: dict[str, tuple[str, str, str]] = {}
        rule_changed = 0
        for row in rows:
            role, policy, kind = classify(
                row.normalized_text,
                list(row.section_path),
                row.is_navigation,
                row.block_type == "table_rows",
            )
            updates[row.chunk_id] = (role, policy, kind)
            if (role, policy, kind) != (row.content_role, row.reuse_policy, row.requirement_kind):
                rule_changed += 1
        logger.info("规则重判完成，标签发生变化 %d 条", rule_changed)

        reviewed = 0
        downgraded = 0
        if arguments.review:
            text_by_id = {row.chunk_id: row.normalized_text for row in rows}
            candidates = tuple(
                ReviewCandidate(chunk_id=chunk_id, text=text_by_id[chunk_id])
                for chunk_id, (_, policy, _) in updates.items()
                if policy in REUSABLE_POLICIES
            )
            logger.info("需要模型复核的可复用切片 %d 条", len(candidates))
            verdicts = await asyncio.to_thread(review_candidates, candidates, logger)
            reviewed = len(verdicts)
            for verdict in verdicts:
                if not verdict.project_specific:
                    continue
                role, _, kind = updates[verdict.chunk_id]
                updates[verdict.chunk_id] = ("project_fact", "same_project_only", kind)
                downgraded += 1
                logger.info(
                    "复核改判为旧项目专属：%s（%s）", verdict.chunk_id[:12], verdict.reason
                )
            logger.info("模型复核完成，改判 %d 条", downgraded)

        async with engine.begin() as connection:
            for chunk_id, (role, policy, kind) in updates.items():
                await connection.execute(
                    text(UPDATE_QUERY),
                    {"chunk_id": chunk_id, "role": role, "policy": policy, "kind": kind},
                )
        logger.info("PostgreSQL 标签已更新")
    finally:
        await engine.dispose()

    client = QdrantClient(url=arguments.qdrant_url)
    try:
        for chunk_id, (role, policy, kind) in updates.items():
            client.set_payload(
                collection_name=COLLECTION_NAME,
                payload={
                    "content_role": role,
                    "reuse_policy": policy,
                    "requirement_kind": kind,
                },
                points=[to_point_id(chunk_id)],
                wait=False,
            )
    finally:
        client.close()
    logger.info("Qdrant payload 已同步")

    distribution: dict[str, int] = {}
    for _, policy, _ in updates.values():
        distribution[policy] = distribution.get(policy, 0) + 1

    return RelabelReport(
        total=len(updates),
        rule_changed=rule_changed,
        reviewed=reviewed,
        review_downgraded=downgraded,
        policy_distribution=distribution,
    )


def parse_arguments() -> RelabelArguments:
    parser = argparse.ArgumentParser(description="重新标注知识切片并同步标签")
    parser.add_argument("--log-file", type=Path, required=True)
    parser.add_argument("--qdrant-url", type=str, default=QDRANT_URL)
    parser.add_argument("--skip-review", action="store_true")
    values = parser.parse_args()
    return RelabelArguments(
        log_file=values.log_file,
        qdrant_url=values.qdrant_url,
        review=not values.skip_review,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(LOGGER_NAME, arguments.log_file)
    logger.info("开始重新标注知识切片")
    try:
        report = asyncio.run(relabel(arguments, logger))
    except Exception:
        logger.exception("重新标注失败")
        return 1
    print(json.dumps(report.model_dump(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
