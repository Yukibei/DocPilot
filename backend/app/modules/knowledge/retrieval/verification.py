"""检索层固定验收。

用知识库中确实存在的事实作为断言基准：检索不准时必须直接失败，
而不是让后续生成环节拿着不相关的证据编出看似合理的内容。
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.contracts import REUSABLE_POLICIES, RetrievalQuery
from app.modules.knowledge.logging_setup import configure_logger
from app.modules.knowledge.retrieval.searcher import EvidenceSearcher


LOGGER_NAME = "docpilot.knowledge.verify_retrieval"

EXPECTED_HITS = (
    ("钢结构防腐涂装设计年限是多少", "30年"),
    ("钢材材质要求", "Q355B"),
)


class VerifyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    log_file: Path
    qdrant_url: str = Field(min_length=1)
    top_k: int = Field(ge=1, le=50)


async def run_verification(arguments: VerifyArguments, logger) -> dict[str, object]:
    searcher = EvidenceSearcher(arguments.qdrant_url)
    checked: list[dict[str, object]] = []
    try:
        for question, expected in EXPECTED_HITS:
            evidences = await searcher.search(
                RetrievalQuery(question=question, top_k=arguments.top_k)
            )
            if not evidences:
                raise ValueError(f"问题「{question}」没有召回任何证据")
            matched = [e for e in evidences if expected in e.normalized_text]
            if not matched:
                raise ValueError(
                    f"问题「{question}」的前 {arguments.top_k} 条证据中没有出现「{expected}」"
                )
            best = matched[0]
            logger.info(
                "命中「%s」｜%s｜%s｜%s｜%s",
                expected,
                best.chunk_id[:12],
                " > ".join(best.section_path),
                best.locator,
                best.normalized_text[:60].replace("\n", " "),
            )
            checked.append(
                {
                    "question": question,
                    "expected": expected,
                    "recalled": len(evidences),
                    "matched": len(matched),
                    "top_chunk_id": best.chunk_id,
                }
            )

        filtered = await searcher.search(
            RetrievalQuery(
                question="现场安装施工方法",
                top_k=arguments.top_k,
                reuse_policies=tuple(sorted(REUSABLE_POLICIES)),
            )
        )
        leaked = [e for e in filtered if e.reuse_policy not in REUSABLE_POLICIES]
        if leaked:
            raise ValueError(f"复用策略过滤失效，混入 {len(leaked)} 条不可复用证据")
        logger.info("复用策略过滤生效，返回 %d 条可复用证据", len(filtered))
    finally:
        await searcher.aclose()

    return {"status": "passed", "checks": checked, "filtered_reusable": len(filtered)}


def parse_arguments() -> VerifyArguments:
    parser = argparse.ArgumentParser(description="知识库检索层固定验收")
    parser.add_argument("--log-file", type=Path, required=True)
    parser.add_argument("--qdrant-url", type=str, required=True)
    parser.add_argument("--top-k", type=int, default=8)
    values = parser.parse_args()
    return VerifyArguments(
        log_file=values.log_file,
        qdrant_url=values.qdrant_url,
        top_k=values.top_k,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(LOGGER_NAME, arguments.log_file)
    logger.info("开始检索层固定验收")
    try:
        report = asyncio.run(run_verification(arguments, logger))
    except Exception:
        logger.exception("检索层验收失败")
        return 1
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
