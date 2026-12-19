"""招标文件解析：从比选/招标文件中拆出应答任务清单与废标风险。

招标文件动辄上万段，整篇送模型既超上下文也不经济。
因此先用规则粗筛出真正构成要求的句子（招标文件里的要求几乎必带情态动词），
再把粗筛结果交给模型归纳成应答章节——规则负责召回，模型负责组织。
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path

from docx import Document
from pypdf import PdfReader
from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.modules.knowledge.intake.document_format import ensure_standard_docx
from app.modules.knowledge.intake.tender_contracts import (
    TenderOutline,
    TenderProfile,
    TenderRequirement,
    TenderSection,
)
from app.services.llm import chat_json


def tender_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


REQUIREMENT_TERMS = re.compile(
    r"应当|应按|应符合|应满足|应采用|应提供|应具备|须|必须|不得|禁止|严禁|"
    r"不少于|不低于|不小于|不大于|不超过|负责|承担|提交|保证"
)
# 技术标只应答技术要求；招标文件里占比更大的合同与法律条款不在应答范围内
# 技术标只应答技术要求。这里刻意只用具体施工术语，不用「材料」「质量」这类
# 宽泛名词——招标文件里的商务与合同条款同样充斥这些词，会把单价、付款、
# 索赔条款一并卷进来，淹没真正需要应答的技术条款。
TECHNICAL_TERMS = re.compile(
    r"钢结构|钢构件|钢材|型钢|钢板|焊接|焊缝|焊工|探伤|涂装|油漆|防腐|防火|"
    r"除锈|抛丸|喷砂|构件|吊装|起重|拼装|预拼装|安装精度|高强螺栓|栓钉|"
    r"深化设计|加工制作|检验批|无损检测|超声波|测量放线|垂直度|挠度|"
    r"BIM|预埋件|柱脚|桁架|网架|屋面|楼承板|压型钢板|"
    r"GB\s?\d|GB/T\s?\d|JGJ|CECS|Q\d{3}[A-Z]?"
)
COMMERCIAL_TERMS = re.compile(
    r"单价|价款|付款|结算|计价|费用|税项|保险|索赔|违约|合同金额|比选总价|"
    r"开办费|清关|发票|保证金|履约保证|工程量清单"
)
# 工程量表与单价表的行会连续出现多个数值，它们不是技术要求，需整行排除
NUMERIC_ROW = re.compile(r"(\d[\d,\.]*\s+){3,}")
# 表格行常以列字母或纯序号开头，这类表头不承载要求
TABLE_HEADER_ROW = re.compile(r"^(?:[A-Z]\s+){3,}")
DISQUALIFY_TERMS = re.compile(
    r"废标|否决|无效标|不予受理|资格性|符合性审查|按废标处理|视为放弃|取消.{0,6}资格"
)
NOISE_TERMS = re.compile(
    r"^目录|^附件|^第[一二三四五六七八九十]+[章节]?\s*$|^\d+(\.\d+)*\s*$|"
    r"共\s?\d+\s?页|样表|样本\s*\)?\s*$|^\(?[ivxIVX]+\)|^\([a-z]\)\s*$|\s{6,}"
)

MIN_LENGTH = 12
MAX_LENGTH = 300
MAX_CANDIDATES = 220
MAX_RISKS = 40

SYSTEM_PROMPT = """你是投标技术标编制助手。用户会给出从招标文件中提取的要求条目。

请把这些要求归纳成投标技术标的应答章节清单。规则：
1. 章节数量控制在 4 到 8 个，标题使用投标文件的惯用表述。
2. 每个章节列出它需要覆盖的要求条目编号（如 R12），只填实际相关的。
3. 每个章节给出 2 到 4 条用于检索企业知识库的查询词，要具体到工艺、材料、指标或措施。
4. 同时提取项目画像：项目名称、业主单位、结构类型、工期要求、质量目标；无法确定的留空字符串。
5. 不要编造招标文件中不存在的要求。
6. 必须返回 JSON 对象：
{"profile":{"project_name":"","owner":"","structure_type":"","duration":"","quality_target":""},
 "sections":[{"heading":"","summary":"","requirement_ids":["R1"],"retrieval_queries":["查询词"]}]}
"""


class RawRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    text: str
    locator: str
    is_disqualifying: bool


class _SectionDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    heading: str = Field(default="")
    summary: str = Field(default="")
    requirement_ids: tuple[str, ...] = Field(default=())
    retrieval_queries: tuple[str, ...] = Field(default=())


class _OutlineDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")

    profile: TenderProfile = Field(default_factory=TenderProfile)
    sections: tuple[_SectionDraft, ...] = Field(default=())


def _is_requirement(text: str) -> tuple[bool, bool]:
    """返回（是否收录，是否废标条款）。判定口径对段落与表格行一致。"""
    if not text or NOISE_TERMS.search(text):
        return False, False
    if not (MIN_LENGTH <= len(text) <= MAX_LENGTH):
        return False, False
    if NUMERIC_ROW.search(text) or TABLE_HEADER_ROW.search(text):
        return False, False
    disqualifying = bool(DISQUALIFY_TERMS.search(text))
    if not REQUIREMENT_TERMS.search(text):
        return False, False
    if not disqualifying:
        if not TECHNICAL_TERMS.search(text):
            return False, False
        if COMMERCIAL_TERMS.search(text):
            return False, False
    return True, disqualifying


def _row_text(row) -> str:
    """合并单元格会让同一段文字在 row.cells 里重复出现，需去重后再拼接。

    单元格内的换行会破坏后续判定与展示，统一压成单空格。
    """
    cells = [re.sub(r"\s+", " ", cell.text).strip() for cell in row.cells]
    return " ".join(dict.fromkeys(part for part in cells if part))


def extract_requirements(path: Path, workspace: Path | None = None) -> tuple[RawRequirement, ...]:
    """粗筛要求条目。

    招标文件的实质要求既在正文段落里，也大量分布在评分表、材料表、
    技术参数表中，因此段落与表格必须同时扫描，只读段落会漏掉整块内容。
    """
    found: list[RawRequirement] = []
    # 跨页表格会被拆成多个 table，同一条要求因此重复出现；按正文去重只保留首次位置
    seen: set[str] = set()

    def collect(text: str, locator: str) -> None:
        accepted, disqualifying = _is_requirement(text)
        if not accepted or text in seen:
            return
        seen.add(text)
        found.append(
            RawRequirement(
                label=f"R{len(found) + 1}",
                text=text,
                locator=locator,
                is_disqualifying=disqualifying,
            )
        )

    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path.resolve()))
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            for line_number, text in enumerate(re.split(r"\n+", page_text), start=1):
                collect(re.sub(r"\s+", " ", text).strip(), f"page:{page_number}:line:{line_number}")
    else:
        normalized = ensure_standard_docx(path.resolve(), workspace or path.parent)
        document = Document(str(normalized.resolve()))
        for position, paragraph in enumerate(document.paragraphs):
            collect(paragraph.text.strip(), f"paragraph:{position}")

        for table_index, table in enumerate(document.tables):
            for row_index, row in enumerate(table.rows):
                collect(_row_text(row), f"table:{table_index}:{row_index}")

    if not found:
        raise ValueError("未从该文件中识别出任何招标要求，请确认上传的是招标/比选文件")
    return tuple(found)


def _select_for_model(candidates: tuple[RawRequirement, ...]) -> tuple[RawRequirement, ...]:
    """条目过多时均匀采样，保证覆盖全文而不是只看开头。"""
    if len(candidates) <= MAX_CANDIDATES:
        return candidates
    step = len(candidates) / MAX_CANDIDATES
    return tuple(candidates[int(i * step)] for i in range(MAX_CANDIDATES))


def build_outline(
    source_filename: str,
    candidates: tuple[RawRequirement, ...],
    logger: logging.Logger,
) -> TenderOutline:
    selected = _select_for_model(candidates)
    logger.info("招标要求候选 %d 条，送入模型 %d 条", len(candidates), len(selected))

    listing = "\n".join(f"{item.label} {item.text}" for item in selected)
    data = chat_json(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"招标文件：{source_filename}\n\n【要求条目】\n{listing}"},
        ],
        model=settings.plan_model,
    )
    draft = _OutlineDraft.model_validate(data)

    by_label = {item.label: item for item in selected}
    sections: list[TenderSection] = []
    for section in draft.sections:
        heading = section.heading.strip()
        if not heading:
            continue
        requirements = tuple(
            TenderRequirement(
                text=by_label[label].text,
                locator=by_label[label].locator,
                is_disqualifying=by_label[label].is_disqualifying,
            )
            for label in section.requirement_ids
            if label in by_label
        )
        sections.append(
            TenderSection(
                heading=heading,
                summary=section.summary.strip(),
                requirements=requirements,
                retrieval_queries=tuple(q for q in section.retrieval_queries if q.strip()),
            )
        )
    if not sections:
        raise ValueError("模型未能归纳出任何应答章节")

    risks = tuple(
        TenderRequirement(
            text=item.text, locator=item.locator, is_disqualifying=True
        )
        for item in candidates
        if item.is_disqualifying
    )[:MAX_RISKS]

    return TenderOutline(
        source_filename=source_filename,
        profile=draft.profile,
        sections=tuple(sections),
        disqualifying_risks=risks,
    )
