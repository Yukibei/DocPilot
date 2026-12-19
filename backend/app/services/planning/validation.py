"""EditPlan 的确定性校验规则。"""
from __future__ import annotations

import re
from typing import Optional

from app.models.plan import EditPlan
from app.services import header_footer
from app.services.planning.blocks import blk_idx as _blk_idx
from app.services.planning.context import get_parsed
from app.services.reference_sections import section_from_id
from app.services.store import Session

_LEADING_NUMBER_RE = re.compile(
    r"^\s*(?:"
    r"\d+(?:\.\d+)*[\.、]?\s*"
    r"|[（(][一二三四五六七八九十百千万]+[）)]\s*"
    r"|第[一二三四五六七八九十百千万\d]+[章节条部分]\s*"
    r")"
)


def _clean_text(text: str) -> str:
    return " ".join(text.split()).strip()


def _anchor_key(text: str) -> str:
    cleaned = _clean_text(text)
    stripped = _LEADING_NUMBER_RE.sub("", cleaned).strip()
    return stripped or cleaned


def _is_anchor_sensitive(block: dict) -> bool:
    if block.get("kind") != "p":
        return False
    text = _clean_text(block.get("text", ""))
    if not text:
        return False
    return block.get("level") is not None or 2 <= len(text) <= 30


def _candidate_scope(anchor: dict, candidate: dict) -> bool:
    anchor_is_heading = anchor.get("level") is not None
    candidate_is_heading = candidate.get("level") is not None
    if anchor_is_heading:
        return candidate_is_heading
    return not candidate_is_heading


def _anchor_ambiguity_error(tag: str, parsed: dict, anchor: dict) -> str | None:
    if not _is_anchor_sensitive(anchor):
        return None
    key = _anchor_key(anchor.get("text", ""))
    if not key:
        return None
    candidates = [
        block for block in parsed["blocks"]
        if _is_anchor_sensitive(block)
        and _candidate_scope(anchor, block)
        and _anchor_key(block.get("text", "")) == key
    ]
    if len(candidates) <= 1:
        return None
    options = "；".join(
        f"{block['id']}: {_clean_text(block.get('text', ''))[:40]}"
        for block in candidates[:8]
    )
    more = "；..." if len(candidates) > 8 else ""
    return (
        f"{tag} 目标锚点“{key}”在目标文档中存在多个候选：{options}{more}。"
        "必须通过 missing_info 让用户确认具体位置，禁止猜测。"
    )


def plan_retry_message(errors: list[str]) -> str:
    detail = "; ".join(errors)
    if any("目标锚点" in error and "多个候选" in error for error in errors):
        return (
            "计划未通过校验：目标位置存在多个候选。禁止猜测或改选其中一个候选；"
            "请重新 emit_plan，将候选位置写入 missing_info（kind=choice）让用户确认。"
            "错误：" + detail
        )
    return "计划未通过校验，请修正后重新 emit_plan。错误：" + detail


def validate_plan(
    session: Session,
    plan: EditPlan,
    user_content: str = "",
    completed_reference_sections: set[tuple[str, str]] | None = None,
) -> list[str]:
    errors: list[str] = []

    reference_assets = [asset for asset in session.assets.values() if asset.kind == "reference"]
    explicit_reference = any(
        asset.asset_id in user_content or asset.name in user_content
        for asset in reference_assets
    )
    reference_terms = ("参考资料", "pdf", "原文", "摘录", "摘要", "总结", "第")
    reference_request = bool(reference_assets) and (
        explicit_reference or any(term in user_content.lower() for term in reference_terms)
    )
    generated_from_reference = any(
        op.op in ("insert_paragraphs", "insert_table", "table_to_text")
        for op in plan.operations
    )
    if reference_request and generated_from_reference and not plan.source_evidence:
        errors.append("计划使用参考资料生成内容，但未提供 source_evidence 来源证据")

    for evidence in plan.source_evidence:
        asset = session.assets.get(evidence.asset_id)
        if asset is None or asset.kind != "reference":
            errors.append(f"来源证据引用了不存在的参考资料: {evidence.asset_id}")
            continue
        if not asset.source_complete:
            pages = "、".join(str(page) for page in asset.missing_text_pages[:12])
            errors.append(
                f"参考资料存在未提取文字的页面（{pages or '未知'}），不能声明完整覆盖"
            )
        section = section_from_id(session.read_reference_text(evidence.asset_id), evidence.section_id)
        if section is None:
            errors.append(f"来源证据 section_id 无效: {evidence.section_id}")
            continue
        if evidence.start_page != section.start_page or evidence.end_page != section.end_page:
            errors.append(
                f"来源证据页码与章节边界不一致，应为 {section.start_page}-{section.end_page} 页"
            )
        if not evidence.coverage_complete:
            errors.append(f"来源章节尚未完整读取: {evidence.section_heading}")
        if (
            completed_reference_sections is not None
            and (evidence.asset_id, evidence.section_id) not in completed_reference_sections
        ):
            errors.append(f"工具读取记录未覆盖完整章节: {evidence.section_heading}")

    def check_file(fid: str) -> Optional[dict]:
        if fid not in session.files:
            errors.append(f"文件不存在: {fid}（可用: {list(session.files)}）")
            return None
        return get_parsed(session, fid)

    def find_block(parsed: dict, bid: str) -> Optional[dict]:
        for block in parsed["blocks"]:
            if block["id"] == bid:
                return block
        return None

    def check_body_blk(
        fid: str, bid: str, want_kind: Optional[str] = None
    ) -> Optional[dict]:
        parsed = check_file(fid)
        if parsed is None:
            return None
        try:
            i = _blk_idx(bid)
        except ValueError as exc:
            errors.append(str(exc))
            return None
        if i >= parsed["block_count"]:
            errors.append(f"{fid} 中不存在 {bid}（共 {parsed['block_count']} 块）")
            return None
        block = find_block(parsed, bid)
        if block is None or block.get("part", "body") != "body":
            errors.append(f"{fid} 中不存在正文块 {bid}")
            return None
        if want_kind and block["kind"] != want_kind:
            errors.append(f"{bid} 不是{'表格' if want_kind=='tbl' else '段落'}块")
            return None
        return block

    def check_blk(fid: str, bid: str, want_kind: Optional[str] = None) -> Optional[dict]:
        parsed = check_file(fid)
        if parsed is None:
            return None
        if header_footer.is_header_footer_id(bid):
            block = find_block(parsed, bid)
            if block is None:
                errors.append(f"{fid} 中不存在页眉页脚块 {bid}")
                return None
        else:
            block = check_body_blk(fid, bid)
            if block is None:
                return None
        if want_kind and block["kind"] != want_kind:
            errors.append(f"{bid} 不是{'表格' if want_kind=='tbl' else '段落'}块")
            return None
        return block

    def check_target_anchor(tag: str, fid: str, bid: str) -> None:
        block = check_blk(fid, bid)
        if block is None:
            return
        parsed = check_file(fid)
        if parsed is None:
            return
        error = _anchor_ambiguity_error(tag, parsed, block)
        if error:
            errors.append(error)

    for n, op in enumerate(plan.operations):
        tag = f"操作#{n+1}({op.op})"
        try:
            if op.op in (
                "copy_blocks",
                "move_blocks",
                "delete_blocks",
                "polish_text",
                "apply_format_preset",
            ):
                check_body_blk(op.source.file_id, op.source.start)
                check_body_blk(op.source.file_id, op.source.end)
                try:
                    if _blk_idx(op.source.start) > _blk_idx(op.source.end):
                        errors.append(f"{tag} 范围颠倒: start > end")
                except ValueError:
                    pass
            if op.op in (
                "copy_blocks",
                "move_blocks",
                "insert_image",
                "insert_table",
                "insert_toc",
                "insert_formula",
                "insert_caption",
            ):
                t = op.target
                if t.position in ("before", "after", "replace"):
                    if not t.anchor:
                        errors.append(f"{tag} target.position={t.position} 但未提供 anchor")
                    elif header_footer.is_header_footer_id(t.anchor):
                        errors.append(
                            f"{tag} 目标锚点 {t.anchor} 是页眉页脚块；"
                            "页眉页脚锚点仅支持 insert_paragraphs，"
                            "全文替换请使用 replace_text"
                        )
                    else:
                        check_body_blk(t.file_id, t.anchor)
                        check_target_anchor(tag, t.file_id, t.anchor)
                else:
                    check_file(t.file_id)
                if op.op in ("copy_blocks", "move_blocks") and t.file_id == op.source.file_id and t.anchor:
                    try:
                        a, s, e = _blk_idx(t.anchor), _blk_idx(op.source.start), _blk_idx(op.source.end)
                        if s <= a <= e:
                            errors.append(f"{tag} 目标锚点落在源范围内")
                    except ValueError:
                        pass
            if op.op == "insert_paragraphs":
                t = op.target
                if t.position in ("before", "after", "replace"):
                    if not t.anchor:
                        errors.append(f"{tag} target.position={t.position} 但未提供 anchor")
                    else:
                        check_target_anchor(tag, t.file_id, t.anchor)
                else:
                    check_file(t.file_id)
            if op.op == "replace_text":
                check_file(op.file_id)
                if not op.find:
                    errors.append(f"{tag} find 为空")
            if op.op == "text_to_table":
                check_body_blk(op.source.file_id, op.source.start)
                check_body_blk(op.source.file_id, op.source.end)
                if not op.cells or not any(op.cells):
                    errors.append(f"{tag} cells 为空")
            if op.op in ("table_to_text", "update_cells", "unmerge_table"):
                check_body_blk(op.file_id, op.table, want_kind="tbl")
            if op.op == "insert_paragraphs" and op.style_like:
                check_blk(op.target.file_id, op.style_like, want_kind="p")
            if op.op == "insert_image":
                asset = session.assets.get(op.asset_id)
                if asset is None:
                    errors.append(f"{tag} 图片资产不存在: {op.asset_id}")
                elif asset.kind != "image":
                    errors.append(f"{tag} asset_id 不是图片: {op.asset_id}")
            if op.op == "insert_table":
                if not op.cells or not any(op.cells):
                    errors.append(f"{tag} cells 为空")
            if op.op == "insert_toc":
                start, end = (int(part) for part in op.levels.split("-", 1))
                if start > end:
                    errors.append(f"{tag} levels 范围颠倒: {op.levels}")
            if op.op == "insert_formula":
                if not op.latex.strip():
                    errors.append(f"{tag} latex 为空")
            if op.op == "insert_footnote":
                t = op.target
                if t.position != "after":
                    errors.append(f"{tag} target.position 暂只支持 after，用于在锚点段落末尾加脚注")
                if not t.anchor:
                    errors.append(f"{tag} 必须提供正文段落 anchor")
                elif header_footer.is_header_footer_id(t.anchor):
                    errors.append(f"{tag} 不能锚定页眉页脚块")
                else:
                    check_body_blk(t.file_id, t.anchor, want_kind="p")
                if not op.text.strip():
                    errors.append(f"{tag} text 为空")
            if op.op == "insert_caption":
                if not op.caption_text.strip():
                    errors.append(f"{tag} caption_text 为空")
        except Exception as exc:
            errors.append(f"{tag} 校验异常: {exc}")

    if not plan.operations and not plan.missing_info:
        errors.append("计划既无操作也无待澄清问题")
    return errors
