"""EditPlan DSL：LLM 规划输出与执行引擎之间的强类型契约。

设计原则：LLM 只产出该结构（JSON），一切文档变更由 executor 确定性执行。
块寻址：解析器为文档 body 每个块级元素（段落/表格）分配全局 id：blk_0, blk_1, ...
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

Position = Literal["before", "after", "replace", "doc_start", "doc_end"]
FormatPreset = Literal["business", "office", "thesis"]
ExecutionMode = Literal["direct", "tracked"]
ReferenceMode = Literal["extract", "faithful_summary", "draft"]


class BlockRange(BaseModel):
    """闭区间块范围 [start, end]，start == end 表示单块。"""

    file_id: str
    start: str = Field(description="起始块 id，如 blk_12")
    end: str = Field(description="结束块 id（含），如 blk_18；单块时与 start 相同")


class Target(BaseModel):
    file_id: str
    anchor: str | None = Field(
        default=None, description="锚点块 id；position 为 doc_start/doc_end 时可空"
    )
    position: Position = "after"


class PolishSpec(BaseModel):
    enabled: bool = True
    instruction: str = "改写为正式书面语，保持原意，长度相近"


class OpCopyBlocks(BaseModel):
    """跨/同文档复制连续块（段落+表格混合），保留样式；可选复制后润色。"""

    op: Literal["copy_blocks"]
    source: BlockRange
    target: Target
    polish: PolishSpec | None = None


class OpMoveBlocks(BaseModel):
    op: Literal["move_blocks"]
    source: BlockRange
    target: Target
    polish: PolishSpec | None = None


class OpDeleteBlocks(BaseModel):
    op: Literal["delete_blocks"]
    source: BlockRange


class OpPolishText(BaseModel):
    """润色既有范围内的段落文本：只替换文字，段落格式与段落数不变。"""

    op: Literal["polish_text"]
    source: BlockRange
    instruction: str = "改写为正式书面语，保持原意，长度相近"


class OpReplaceText(BaseModel):
    op: Literal["replace_text"]
    file_id: str
    find: str
    replace: str
    max_count: int = Field(default=0, description="0 表示替换全部")


class OpInsertParagraphs(BaseModel):
    """在锚点位置插入新段落；style_like 指定模仿某块的段落样式。"""

    op: Literal["insert_paragraphs"]
    target: Target
    texts: list[str]
    style_like: str | None = Field(
        default=None, description="模仿此块 id 的段落样式；空则用正文样式"
    )


class OpInsertImage(BaseModel):
    """把会话中已上传的图片资产插入到目标 Word 文档。"""

    op: Literal["insert_image"]
    target: Target
    asset_id: str = Field(description="通过图片上传接口返回的 asset_id")
    width_cm: float = Field(default=12.0, ge=1.0, le=17.0, description="图片显示宽度，单位厘米")
    caption: str | None = Field(default=None, description="可选图片说明，插入在图片下方")


class OpInsertTable(BaseModel):
    """把 LLM 结构化好的二维数据作为新表格插入到目标 Word 文档。"""

    op: Literal["insert_table"]
    target: Target
    cells: list[list[str]] = Field(description="含表头的二维表数据")
    header: bool = True
    title: str | None = Field(default=None, description="可选表格标题；执行器会移除源文档编号前缀")


class OpInsertTOC(BaseModel):
    """插入 Word 目录域；真实页码由 Word/LibreOffice 刷新。"""

    op: Literal["insert_toc"]
    target: Target
    title: str = "目录"
    levels: str = Field(default="1-3", pattern=r"^[1-9]-[1-9]$")


class OpInsertFormula(BaseModel):
    """把 LaTeX 公式转换为 Word 可编辑 OMML 并插入目标位置。"""

    op: Literal["insert_formula"]
    target: Target
    latex: str = Field(description=r"LaTeX 公式，如 \frac{a}{b}")
    display: bool = Field(default=False, description="True=独立公式段落；False=行内公式")


class OpInsertFootnote(BaseModel):
    """在正文段落末尾插入脚注引用，并写入 Word footnotes part。"""

    op: Literal["insert_footnote"]
    target: Target
    text: str = Field(min_length=1, description="脚注正文")


class OpInsertCaption(BaseModel):
    """插入基于 SEQ 域代码的图/表题注，可选生成书签。"""

    op: Literal["insert_caption"]
    target: Target
    seq_name: Literal["Figure", "Table"]
    caption_text: str = Field(min_length=1, description="题注说明文字，不含编号")
    label: str = Field(default="", description="题注前缀；空值时 Figure=图，Table=表")
    bookmarkable: bool = True
    bookmark_name: str | None = Field(default=None, description="可选书签名；空则自动生成")


class OpTextToTable(BaseModel):
    """把 source 段落范围替换为表格；cells 由 LLM 在规划时结构化好。"""

    op: Literal["text_to_table"]
    source: BlockRange
    cells: list[list[str]] = Field(description="含表头的二维表数据")
    header: bool = True


class OpTableToText(BaseModel):
    """把表格块替换为段落文本；texts 由 LLM 在规划时改写好。"""

    op: Literal["table_to_text"]
    file_id: str
    table: str = Field(description="表格块 id")
    texts: list[str]


class CellUpdate(BaseModel):
    row: int
    col: int
    text: str


class OpUpdateCells(BaseModel):
    op: Literal["update_cells"]
    file_id: str
    table: str
    updates: list[CellUpdate]


class OpUnmergeTable(BaseModel):
    op: Literal["unmerge_table"]
    file_id: str
    table: str


class FormatOverride(BaseModel):
    """覆盖预设的具体格式参数；配合 read_formats 工具实现"模板分析→套用"。"""

    font: str | None = Field(default=None, description="中西文字体名，如 仿宋_GB2312")
    size_pt: float | None = Field(default=None, ge=5, le=72, description="字号（磅）")
    line_spacing: float | None = Field(default=None, ge=0.5, le=5, description="行距倍数")


class OpApplyFormatPreset(BaseModel):
    """对指定块范围应用基础格式预设；override 可用模板实测参数覆盖预设值。"""

    op: Literal["apply_format_preset"]
    source: BlockRange
    preset: FormatPreset = "business"
    override: FormatOverride | None = None


Operation = Annotated[
    OpCopyBlocks
    | OpMoveBlocks
    | OpDeleteBlocks
    | OpPolishText
    | OpReplaceText
    | OpInsertParagraphs
    | OpInsertImage
    | OpInsertTable
    | OpInsertTOC
    | OpInsertFormula
    | OpInsertFootnote
    | OpInsertCaption
    | OpTextToTable
    | OpTableToText
    | OpUpdateCells
    | OpUnmergeTable
    | OpApplyFormatPreset,
    Field(discriminator="op"),
]


class MissingInfo(BaseModel):
    """需求模糊时必须向用户补收的信息；前端渲染为强制表单。"""

    key: str
    question: str
    kind: Literal["text", "choice"] = "text"
    options: list[str] = Field(default_factory=list)
    required: bool = True


class SourceEvidence(BaseModel):
    """计划所依据的参考资料范围，供校验、预览和追溯。"""

    asset_id: str
    asset_name: str = ""
    section_id: str
    section_heading: str
    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)
    mode: ReferenceMode = "faithful_summary"
    coverage_complete: bool = False
    notes: str = ""


class EditPlan(BaseModel):
    summary: str = Field(description="用一句话向用户说明将要做什么")
    operations: list[Operation] = Field(default_factory=list)
    missing_info: list[MissingInfo] = Field(default_factory=list)
    risk_notes: str = ""
    source_evidence: list[SourceEvidence] = Field(default_factory=list)

    def needs_clarification(self) -> bool:
        return len(self.missing_info) > 0


class AffectedFile(BaseModel):
    """一次计划执行后产生新版本的文件。"""

    file_id: str
    new_version: int


class OperationCheckpoint(BaseModel):
    """某个操作执行前的文件快照，用于事后回滚到该步之前。"""

    op_index: int
    op_type: str
    snapshots: dict[str, str] = Field(
        default_factory=dict,
        description="file_id -> 相对会话根目录的 docx 快照路径",
    )


class PlanRecord(BaseModel):
    """计划在会话中的存档与状态。"""

    plan_id: str
    plan: EditPlan
    base_versions: dict[str, int] = Field(default_factory=dict)
    status: Literal["draft", "running", "executed", "rejected", "failed"] = "draft"
    error: str = ""
    affected_files: list[AffectedFile] = Field(default_factory=list)
    checkpoints: list[OperationCheckpoint] = Field(default_factory=list)
