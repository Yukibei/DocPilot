"""受约束生成的命令行入口。

核验未通过时仍然产出文件，但会改名标记为拦截稿：
问题必须让人看得见，而不是悄悄产出一份看起来正常的正式文件。
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.assembly.docx_writer import render_document
from app.modules.knowledge.generation.orchestrator import generate_document
from app.modules.knowledge.logging_setup import configure_logger


LOGGER_NAME = "docpilot.knowledge.generate"
EXIT_VERIFICATION_BLOCKED = 2


class GenerateArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requirement: str = Field(min_length=1)
    output: Path
    log_file: Path
    qdrant_url: str = Field(min_length=1)
    top_k: int = Field(ge=1, le=50)


def parse_arguments() -> GenerateArguments:
    parser = argparse.ArgumentParser(description="基于知识库受约束生成投标文档")
    parser.add_argument("--requirement", type=str, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log-file", type=Path, required=True)
    parser.add_argument("--qdrant-url", type=str, required=True)
    parser.add_argument("--top-k", type=int, default=8)
    values = parser.parse_args()
    return GenerateArguments(
        requirement=values.requirement,
        output=values.output,
        log_file=values.log_file,
        qdrant_url=values.qdrant_url,
        top_k=values.top_k,
    )


def main() -> int:
    arguments = parse_arguments()
    logger = configure_logger(LOGGER_NAME, arguments.log_file)
    logger.info("开始受约束生成")
    try:
        result = asyncio.run(
            generate_document(
                requirement=arguments.requirement,
                qdrant_url=arguments.qdrant_url,
                top_k=arguments.top_k,
                logger=logger,
            )
        )
    except Exception:
        logger.exception("生成失败")
        return 1

    verdict = result.verification.verdict
    output_path = arguments.output
    if verdict == "blocked":
        output_path = output_path.with_name(
            f"{output_path.stem}-拦截稿{output_path.suffix}"
        )
    elif verdict == "needs_supplement":
        output_path = output_path.with_name(
            f"{output_path.stem}-待补稿{output_path.suffix}"
        )

    logger.info("正在组装 Word")
    try:
        written = render_document(result, output_path)
    except Exception:
        logger.exception("Word 组装失败")
        return 1

    report = result.verification
    print(
        json.dumps(
            {
                "status": verdict,
                "title": result.title,
                "output": str(written),
                "section_count": len(result.sections),
                "evidence_count": len(result.evidences),
                "citation_coverage": round(report.citation_coverage, 4),
                "unsupported_claims": report.unsupported_claims,
                "number_conflicts": report.number_conflicts,
                "unsupported_notices": report.unsupported_notices,
                "requirement_answered": report.requirement_answered,
                "requirement_total": report.requirement_total,
            },
            ensure_ascii=False,
        )
    )
    return 0 if verdict == "passed" else EXIT_VERIFICATION_BLOCKED


if __name__ == "__main__":
    raise SystemExit(main())
