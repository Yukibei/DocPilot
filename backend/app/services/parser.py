"""文档解析器：docx → 块索引 + 章节树 + LLM 文档地图。

关键约定：`iter_body_blocks()` 是 blk_* 编号的唯一事实来源，
解析（本模块）与执行（executor）共用它，保证寻址一致。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from docx import Document
from docx.document import Document as _Doc
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.models.document import OutlineNode, ParsedDocument, ParagraphBlock, TableBlock
from app.services import header_footer
from app.services.table_analysis import analyze_table

W_P = qn("w:p")
W_TBL = qn("w:tbl")
W_SDT = qn("w:sdt")
W_SDT_CONTENT = qn("w:sdtContent")

_HEADING_RE = re.compile(r"^(?:heading|标题)\s*(\d)$", re.IGNORECASE)


def iter_body_blocks(doc: _Doc) -> List[Tuple[str, Any]]:
    """按文档顺序展平 body 中的块级元素，返回 [(kind, lxml_element)]。

    kind ∈ {"p", "tbl"}；w:sdt（如目录）展开其内容。
    """
    blocks: List[Tuple[str, Any]] = []

    def walk(container) -> None:
        for child in container.iterchildren():
            if child.tag == W_P:
                blocks.append(("p", child))
            elif child.tag == W_TBL:
                blocks.append(("tbl", child))
            elif child.tag == W_SDT:
                content = child.find(W_SDT_CONTENT)
                if content is not None:
                    walk(content)

    walk(doc.element.body)
    return blocks


def _para_outline_level(doc: _Doc, p_el) -> Optional[int]:
    """段落大纲级别：0-8 对应标题1-9；None 表示正文。"""
    ppr = p_el.find(qn("w:pPr"))
    if ppr is not None:
        lvl = ppr.find(qn("w:outlineLvl"))
        if lvl is not None:
            try:
                v = int(lvl.get(qn("w:val")))
                return v if 0 <= v <= 8 else None
            except (TypeError, ValueError):
                pass
    # 回退：样式名匹配 Heading N / 标题 N
    para = Paragraph(p_el, doc)
    try:
        style = para.style
        while style is not None:
            m = _HEADING_RE.match((style.name or "").strip())
            if m:
                return int(m.group(1)) - 1
            el = style.element
            lvl = el.find(qn("w:pPr") + "/" + qn("w:outlineLvl"))
            if lvl is not None:
                try:
                    return int(lvl.get(qn("w:val")))
                except (TypeError, ValueError):
                    pass
            style = style.base_style
    except Exception:
        pass
    return None


def _table_dims(tbl_el) -> Tuple[int, int]:
    rows = tbl_el.findall(qn("w:tr"))
    n_rows = len(rows)
    n_cols = 0
    if rows:
        # 用 gridCol 数更准（tc 会被合并单元格吞并）
        grid = tbl_el.find(qn("w:tblGrid"))
        if grid is not None:
            n_cols = len(grid.findall(qn("w:gridCol")))
        else:
            n_cols = len(rows[0].findall(qn("w:tc")))
    return n_rows, n_cols


def _cell_text(tc_el, limit: int = 100) -> str:
    text = "".join(t.text or "" for t in tc_el.iter(qn("w:t")))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _table_rows_text(tbl_el, max_rows: int = 0, cell_limit: int = 100) -> List[List[str]]:
    out: List[List[str]] = []
    for i, tr in enumerate(tbl_el.findall(qn("w:tr"))):
        if max_rows and i >= max_rows:
            break
        out.append([_cell_text(tc, cell_limit) for tc in tr.findall(qn("w:tc"))])
    return out


def parse_document_model(path: str, file_id: str, name: str) -> ParsedDocument:
    """解析 docx 为块索引与章节树。结果按版本缓存于 FileEntry。"""
    doc = Document(path)
    raw_blocks = iter_body_blocks(doc)

    blocks: list[ParagraphBlock | TableBlock] = []
    outline: list[OutlineNode] = []
    stack: list[OutlineNode] = []

    for i, (kind, el) in enumerate(raw_blocks):
        bid = f"blk_{i}"
        if kind == "p":
            para = Paragraph(el, doc)
            text = para.text.strip()
            level = _para_outline_level(doc, el)
            try:
                style_name = para.style.name or ""
            except Exception:
                style_name = ""
            entry = ParagraphBlock(
                id=bid,
                style=style_name,
                level=level,
                text=text,
            )
            blocks.append(entry)
            if level is not None and text:
                node = OutlineNode(id=bid, title=text, level=level)
                while stack and stack[-1].level >= level:
                    stack.pop()
                (stack[-1].children if stack else outline).append(node)
                stack.append(node)
        else:
            n_rows, n_cols = _table_dims(el)
            analysis = analyze_table(el)
            entry = TableBlock(
                id=bid,
                rows=n_rows,
                cols=n_cols,
                preview=_table_rows_text(el, max_rows=2, cell_limit=30),
                merged_regions=analysis.merged_regions,
                has_nested_tables=analysis.has_nested_tables,
            )
            blocks.append(entry)

    blocks.extend(header_footer.iter_header_footer_blocks(doc))

    return ParsedDocument(
        file_id=file_id,
        name=name,
        block_count=len(raw_blocks),
        blocks=blocks,
        outline=outline,
    )


def parse_document(path: str, file_id: str, name: str) -> Dict[str, Any]:
    return parse_document_model(path, file_id, name).model_dump()


# ---------------------------------------------------------------- LLM 视图 ----

def doc_map_for_llm(parsed: Dict[str, Any], max_chars: int = 6000) -> str:
    """紧凑文档地图：章节树 + 表格清单 + 头部块示例，控制 token。"""
    lines: List[str] = [
        f"文件 {parsed['file_id']}《{parsed['name']}》共 {parsed['block_count']} 个正文块 "
        f"(blk_0 ~ blk_{parsed['block_count']-1})"
    ]

    def walk(nodes: List[dict], depth: int) -> None:
        for n in nodes:
            lines.append("  " * depth + f"- [{n['id']}] {n['title'][:60]}")
            walk(n.get("children", []), depth + 1)

    if parsed["outline"]:
        lines.append("章节结构：")
        walk(parsed["outline"], 1)
    else:
        lines.append("（无标题样式，未识别出章节结构）")

    tables = [b for b in parsed["blocks"] if b["kind"] == "tbl"]
    if tables:
        lines.append("表格清单：")
        for t in tables[:80]:
            head = " | ".join(t["preview"][0]) if t["preview"] else ""
            flags = []
            if t.get("merged_regions"):
                flags.append(f"合并区域{len(t['merged_regions'])}处")
            if t.get("has_nested_tables"):
                flags.append("含嵌套表格")
            suffix = f" ({'，'.join(flags)})" if flags else ""
            lines.append(f"  - [{t['id']}] {t['rows']}行×{t['cols']}列{suffix} 首行: {head[:80]}")
        if len(tables) > 80:
            lines.append(f"  …还有 {len(tables)-80} 张表格")

    hf_blocks = [b for b in parsed["blocks"] if b.get("part") == "header_footer"]
    if hf_blocks:
        lines.append("页眉页脚块：")
        for block in hf_blocks[:80]:
            text = block.get("text", "")
            lines.append(
                f"  - [{block['id']}][第{block.get('section', 0)}节 "
                f"{block.get('hf_type', '')}] {text[:80]}"
            )
        if len(hf_blocks) > 80:
            lines.append(f"  …还有 {len(hf_blocks)-80} 个页眉页脚块")

    text = "\n".join(lines)
    return text[:max_chars] + ("\n…(地图截断)" if len(text) > max_chars else "")


def render_blocks_text(
    path: str, start_idx: int, end_idx: int, cell_limit: int = 120
) -> str:
    """read_blocks 工具的实现：渲染指定范围块的完整内容供 LLM 阅读。"""
    doc = Document(path)
    raw = iter_body_blocks(doc)
    end_idx = min(end_idx, len(raw) - 1)
    lines: List[str] = []
    for i in range(max(0, start_idx), end_idx + 1):
        kind, el = raw[i]
        if kind == "p":
            para = Paragraph(el, doc)
            lvl = _para_outline_level(doc, el)
            tag = f"标题{lvl+1}" if lvl is not None else "正文"
            lines.append(f"[blk_{i}][{tag}] {para.text}")
        else:
            n_rows, n_cols = _table_dims(el)
            lines.append(f"[blk_{i}][表格 {n_rows}行×{n_cols}列]")
            for row in _table_rows_text(el, cell_limit=cell_limit):
                lines.append("  | " + " | ".join(row) + " |")
    return "\n".join(lines)


def search_blocks(path: str, query: str, limit: int = 20) -> str:
    """search_text 工具的实现：全文检索，返回命中块及少量上下文。"""
    doc = Document(path)
    raw = iter_body_blocks(doc)
    q = query.strip().lower()
    hits: List[str] = []
    for i, (kind, el) in enumerate(raw):
        if kind == "p":
            text = "".join(t.text or "" for t in el.iter(qn("w:t")))
            if q in text.lower():
                hits.append(f"[blk_{i}][正文] {text.strip()[:160]}")
        else:
            rows = _table_rows_text(el, cell_limit=60)
            joined = " ".join(c for r in rows for c in r)
            if q in joined.lower():
                n_rows, n_cols = _table_dims(el)
                first = " | ".join(rows[0]) if rows else ""
                hits.append(f"[blk_{i}][表格 {n_rows}×{n_cols}] 首行: {first[:120]}")
        if len(hits) >= limit:
            hits.append("…(命中过多已截断)")
            break
    if len(hits) < limit:
        for block in header_footer.iter_header_footer_blocks(doc):
            if q in block.text.lower():
                hits.append(f"[{block.id}][页眉页脚 {block.hf_type}] {block.text[:160]}")
            if len(hits) >= limit:
                hits.append("…(命中过多已截断)")
                break
    return "\n".join(hits) if hits else f"未找到包含「{query}」的内容"


def _para_format_line(doc: _Doc, i: int, el, tag: str) -> str:
    """采样一个段落的实际格式：字体/字号/行距/对齐（run 显式格式优先，回退样式链）。"""
    para = Paragraph(el, doc)
    run = next((r for r in para.runs if r.text.strip()), None)

    def _east_asia(rpr_holder) -> str | None:
        el_ = getattr(rpr_holder, "_element", None)
        if el_ is None:
            el_ = getattr(rpr_holder, "element", None)
        node = el_.find(qn("w:rPr") + "/" + qn("w:rFonts")) if el_ is not None else None
        return node.get(qn("w:eastAsia")) if node is not None else None

    font = size = None
    if run is not None:
        font = _east_asia(run) or run.font.name
        size = run.font.size.pt if run.font.size else None
    style = para.style
    while style is not None and (font is None or size is None):
        font = font or _east_asia(style) or style.font.name
        size = size or (style.font.size.pt if style.font.size else None)
        style = style.base_style
    fmt = para.paragraph_format
    spacing = fmt.line_spacing
    spacing_s = f"{spacing:.2f}倍" if isinstance(spacing, float) else (
        f"{spacing.pt:.0f}磅" if spacing else "默认"
    )
    align = {0: "左", 1: "居中", 2: "右", 3: "两端"}.get(
        int(fmt.alignment) if fmt.alignment is not None else -1, "默认"
    )
    try:
        style_name = para.style.name or ""
    except Exception:
        style_name = ""
    sample = para.text.strip()[:24]
    return (
        f"[{tag}] 样式={style_name} 字体={font or '默认'} "
        f"字号={f'{size:.1f}pt' if size else '默认'} 行距={spacing_s} 对齐={align}"
        f"  (样本 blk_{i}「{sample}」)"
    )


def read_formats(path: str) -> str:
    """read_formats 工具的实现：提取标题各级与正文的格式规范，供"模板分析→套用"。"""
    doc = Document(path)
    raw = iter_body_blocks(doc)
    seen: dict[str, str] = {}
    for i, (kind, el) in enumerate(raw):
        if kind != "p":
            continue
        text = "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()
        if not text:
            continue
        lvl = _para_outline_level(doc, el)
        tag = f"标题{lvl+1}" if lvl is not None else "正文"
        if tag not in seen:
            seen[tag] = _para_format_line(doc, i, el, tag)
        if "正文" in seen and len(seen) >= 5:
            break
    if not seen:
        return "该文档没有可采样的文本段落"
    order = sorted(seen, key=lambda t: (t == "正文", t))
    return "格式规范采样（每类取首个样本）：\n" + "\n".join(seen[t] for t in order)
