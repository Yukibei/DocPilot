"""施工组织设计总体、方案与质量章节。"""
from __future__ import annotations

from docx.document import Document as DocumentType
from docx.enum.text import WD_ALIGN_PARAGRAPH

from app.modules.tenders.generation.models import ProjectFacts
from app.modules.tenders.generation.styles import add_body, add_table, shade_paragraph


def _heading(doc: DocumentType, text: str, level: int = 1) -> None:
    doc.add_heading(text, level=level)


def _note(doc: DocumentType, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.add_run(text)
    shade_paragraph(paragraph, "E2F0D9")


def _cover_and_completeness(doc: DocumentType, facts: ProjectFacts) -> None:
    doc.add_page_break()
    _heading(doc, "十三、技术标投标文件封面")
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = 100
    paragraph.add_run(f"{facts.project_name}\n\n技术投标文件\n（施工组织设计）")
    _note(
        doc,
        "提交前应按招标文件确认是否采用暗标。若采用暗标，本部分不得出现投标人名称、标识、人员姓名、"
        "证件号码或其他能够识别投标人身份的信息。",
    )
    doc.add_page_break()
    _heading(doc, "十四、内容完整性和编制水平")
    add_body(
        doc,
        "本施工组织设计围绕总体认识、施工部署、重点难点、主要工序、质量、安全、水土保持、进度、"
        "总布置、资源、文明施工和环境保护展开。提交前应逐项对照第三章评分因素与第七章技术标准复核。",
    )
    add_table(
        doc,
        ["校核维度", "控制要求", "提交前检查"],
        [
            ["完整性", "第九章组成项与技术附表齐备", "逐项勾稽"],
            ["一致性", "工期、质量、范围、资源和进度一致", "交叉复核"],
            ["身份信息", "符合明标或暗标要求", "全文检索及人工检查"],
            ["版式", "表格完整、图片清晰、目录页码准确", "渲染检查"],
        ],
        [1800, 5200, 2180],
    )


def _scheme(doc: DocumentType, facts: ProjectFacts) -> None:
    _heading(doc, "十五、施工方案与技术措施")
    _heading(doc, "15.1 项目总体认识", 2)
    add_body(
        doc,
        f"本项目建设地点为{facts.location}，招标范围为{facts.scope}。施工组织应结合图纸、工程量清单、"
        "现场调查和地质水文资料，识别作业面、交通、交叉施工、环境保护及外部协调条件。",
    )
    add_body(
        doc,
        f"总体目标是在{facts.duration}内完成合同工作，质量达到“{facts.quality}”，并确保安全生产、"
        "文明施工、环境保护和水土保持全过程受控。",
    )
    _heading(doc, "15.2 总体施工部署", 2)
    add_body(
        doc,
        "施工按“调查先行、样板引路、分区展开、流水推进、过程验收、及时恢复”组织。作业区划分、"
        "班组数量和资源配置必须依据施工图、清单工程量和现场条件在提交前量化。",
    )
    add_table(
        doc,
        ["阶段", "主要工作", "控制成果"],
        [
            ["准备", "图纸会审、复测、调查、临建和专项方案", "开工条件验收"],
            ["先导", "试验段、材料验证、参数确认", "样板和作业指导书"],
            ["展开", "按批准作业面组织主体及附属工程", "计划闭环与过程验收"],
            ["收尾", "缺陷处理、恢复、资料组卷、验收移交", "实体与资料同步"],
        ],
        [1600, 5000, 2580],
    )
    _heading(doc, "15.3 施工准备与测量控制", 2)
    add_body(
        doc,
        "开工前核对控制点、水准点、设计边线、地形、地下及架空设施、进场道路、材料供应和弃料去向。"
        "建立独立复核的测量控制网，关键部位实行换手复测和成果签认。",
    )
    _heading(doc, "15.4 主要工序方法", 2)
    methods = (
        ("15.4.1 场地清理与保护", "按批准范围分段清理，保护表土、植被、既有设施和居民通行，严禁超范围扰动。"),
        ("15.4.2 土方与基础", "按设计断面分层分段施工，控制开挖、支护、排水、基面验收、回填材料和压实质量。"),
        ("15.4.3 主体结构", "依据图纸中的实际结构型式分别编制作业指导书，控制材料、连接、尺寸、强度和外观。"),
        ("15.4.4 混凝土及砌筑", "原材料检验合格后使用，配合比经验证，控制模板、钢筋、浇筑、振捣、养护和施工缝。"),
        ("15.4.5 恢复与验收", "每段主体完成后及时恢复道路、排水、植被和临时占地，实体、签证、影像与质量资料同步归档。"),
    )
    for title, text in methods:
        _heading(doc, title, 3)
        add_body(doc, text)
    _heading(doc, "15.5 重点难点及对策", 2)
    add_table(
        doc,
        ["重点难点", "主要风险", "针对性措施"],
        [
            ["多作业面组织", "接口多、进度不均", "分区负责、统一计划，关键资源动态调配"],
            ["水文及天气变化", "积水、冲刷、人员设备风险", "预警联动、可靠排水、停工撤离阈值"],
            ["环境与水保", "裸土、浑水、植被损伤", "分段开挖、同步防护恢复、合规排放"],
            ["材料与交通", "运输受限、周边影响", "路线核定、错峰运输、限速保洁和交通疏导"],
            ["隐蔽工程", "覆盖后难以核验", "覆盖前联合验收、测量复核、影像与签证归档"],
        ],
        [1900, 2600, 4680],
        8.5,
    )


def _quality(doc: DocumentType, facts: ProjectFacts) -> None:
    _heading(doc, "十六、质量管理体系与措施")
    add_body(doc, f"质量目标：达到“{facts.quality}”。具体分项指标须依据适用验收规范和招标要求核定。")
    add_body(
        doc,
        "建立项目决策、质量管理、专业工程和班组执行责任链，实行图纸会审、技术交底、材料报验、"
        "样板确认、三检制、旁站见证、隐蔽验收和资料同步制度。未经检验或不合格材料不得使用。",
    )
    add_table(
        doc,
        ["控制环节", "检查内容", "记录与处置"],
        [
            ["进场材料", "规格、合格证、复验和适用性", "报验单及复试报告"],
            ["测量放样", "轴线、高程、断面和控制点", "复核记录及成果签认"],
            ["隐蔽工程", "基面、连接、预埋和防护", "覆盖前联合验收及影像"],
            ["实体质量", "尺寸、强度、密实、外观和功能", "实测实量及质量评定"],
            ["不合格项", "隔离、原因、纠正和复验", "闭环后方可转序"],
        ],
        [1800, 4100, 3280],
    )


def add_core_sections(doc: DocumentType, facts: ProjectFacts) -> None:
    _cover_and_completeness(doc, facts)
    _scheme(doc, facts)
    _quality(doc, facts)


__all__ = ["add_core_sections"]
