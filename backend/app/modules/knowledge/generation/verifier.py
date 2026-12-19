"""确定性事实核验。

不依赖模型自我评价，只做可复现的规则校验：模型可能声称自己有依据，
因此引用覆盖率、数字溯源与招标要求覆盖必须由代码独立判定。

三项指标彼此独立，不能互相顶替：
- 引用覆盖率：断言段落里有多少挂上了证据（有据）
- 数字溯源：段落中的数字能否在所引证据原文中找到（不编）
- 要求覆盖：招标要求是否被逐条响应（答全）
"""
from __future__ import annotations

import re

from app.modules.knowledge.contracts import (
    Evidence,
    GeneratedSection,
    VerificationIssue,
    VerificationReport,
)


NUMBER_PATTERN = re.compile(r"\d+(?:\.\d+)?")


def _extract_numbers(text: str) -> set[str]:
    return set(NUMBER_PATTERN.findall(text))


def _cited_corpus(
    evidence_ids: tuple[str, ...],
    evidence_map: dict[str, Evidence],
) -> str:
    return " ".join(
        evidence_map[evidence_id].normalized_text
        for evidence_id in evidence_ids
        if evidence_id in evidence_map
    )


def verify_sections(
    sections: tuple[GeneratedSection, ...],
    evidences: tuple[Evidence, ...],
    requirement_labels: tuple[str, ...] = (),
) -> VerificationReport:
    evidence_map = {evidence.chunk_id: evidence for evidence in evidences}
    issues: list[VerificationIssue] = []
    paragraph_index = 0
    asserted = 0
    supported = 0
    unsupported_claims = 0
    number_conflicts = 0
    unsupported_notices = 0
    answered: set[str] = set()

    for section in sections:
        for paragraph in section.paragraphs:
            answered.update(paragraph.responds_to)

            if paragraph.is_unsupported:
                # 主动标注的缺口不是编造，但必须计数并上报，否则满篇缺口也会显示通过
                unsupported_notices += 1
                issues.append(
                    VerificationIssue(
                        kind="missing_material",
                        detail="该段标注为资料未提供，需人工补充后方可交付",
                        paragraph_index=paragraph_index,
                    )
                )
                paragraph_index += 1
                continue

            asserted += 1
            unknown_ids = [
                evidence_id
                for evidence_id in paragraph.evidence_ids
                if evidence_id not in evidence_map
            ]
            if unknown_ids:
                unsupported_claims += 1
                issues.append(
                    VerificationIssue(
                        kind="unknown_evidence",
                        detail=f"引用了不存在的证据：{'、'.join(unknown_ids)}",
                        paragraph_index=paragraph_index,
                    )
                )
                paragraph_index += 1
                continue

            if not paragraph.evidence_ids:
                unsupported_claims += 1
                issues.append(
                    VerificationIssue(
                        kind="no_evidence",
                        detail="段落没有任何证据支撑，且未标记为待人工补充",
                        paragraph_index=paragraph_index,
                    )
                )
                paragraph_index += 1
                continue

            supported += 1
            corpus = _cited_corpus(paragraph.evidence_ids, evidence_map)
            missing = sorted(
                number
                for number in _extract_numbers(paragraph.text)
                if number not in corpus
            )
            if missing:
                number_conflicts += 1
                issues.append(
                    VerificationIssue(
                        kind="number_not_in_evidence",
                        detail=f"数字 {'、'.join(missing)} 未出现在所引证据原文中",
                        paragraph_index=paragraph_index,
                    )
                )

            manual_review = [
                evidence_map[evidence_id].section_path[-1]
                for evidence_id in paragraph.evidence_ids
                if evidence_map[evidence_id].needs_manual_review
            ]
            if manual_review:
                issues.append(
                    VerificationIssue(
                        kind="cross_project_reuse",
                        detail=(
                            "引用了旧项目专属证据，仅可借鉴方法："
                            f"{'、'.join(manual_review)}"
                        ),
                        paragraph_index=paragraph_index,
                    )
                )
            paragraph_index += 1

    unanswered = [label for label in requirement_labels if label not in answered]
    for label in unanswered:
        issues.append(
            VerificationIssue(
                kind="requirement_unanswered",
                detail=f"招标要求 {label} 未被任何段落响应",
                paragraph_index=0,
            )
        )

    coverage = supported / asserted if asserted else 0.0
    return VerificationReport(
        citation_coverage=coverage,
        unsupported_claims=unsupported_claims,
        number_conflicts=number_conflicts,
        unsupported_notices=unsupported_notices,
        requirement_total=len(requirement_labels),
        requirement_answered=len(requirement_labels) - len(unanswered),
        issues=tuple(issues),
    )
