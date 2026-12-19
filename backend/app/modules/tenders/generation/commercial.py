"""第九章商务组成项的安全底稿。"""
from __future__ import annotations

from docx.document import Document as DocumentType
from docx.enum.text import WD_ALIGN_PARAGRAPH

from app.modules.tenders.generation.models import ProjectFacts
from app.modules.tenders.generation.styles import add_body, add_table, shade_paragraph

PENDING = "【待投标人填写】"
ATTACH = "【待附真实证明材料】"


def _heading(doc: DocumentType, text: str, level: int = 1) -> None:
    doc.add_heading(text, level=level)


def _notice(doc: DocumentType, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.add_run(text)
    shade_paragraph(paragraph, "FFF2CC")


def add_contents(doc: DocumentType) -> None:
    _heading(doc, "编制目录")
    add_table(
        doc,
        ["组成项", "内容"],
        [
            ["一至八", "封面、投标函、附录、身份证明、授权、保证、账户、承诺函"],
            ["九至十三", "已标价工程量清单、商务资料、分包、资格资料、技术标封面"],
            ["十四至二十三", "施工组织设计及技术附表"],
        ],
        [1600, 7580],
    )
    _notice(
        doc,
        "本文件是可编辑编制底稿。投标人名称、报价、证照、业绩、人员、账户、签章和证明材料"
        "均不得由系统推定，必须以投标人真实资料补齐并复核。",
    )


def add_bid_documents(doc: DocumentType, facts: ProjectFacts) -> None:
    _heading(doc, "一、封面")
    for line in (
        f"项目名称：{facts.project_name}",
        f"标段名称：{facts.section_name}",
        "文件名称：投标文件（商务部分）",
        f"投标人：{PENDING}（盖单位电子章）",
        f"法定代表人或委托代理人：{PENDING}（电子签章）",
        f"日期：{PENDING}",
    ):
        add_body(doc, line)
    _heading(doc, "二、投标函")
    add_body(doc, f"致：{facts.tenderer}")
    add_body(
        doc,
        f"1．我方已研究{facts.project_name}招标文件，愿以人民币（大写）{PENDING}（¥{PENDING}元）"
        "的投标总报价，按合同约定实施、完成承包工程并修补缺陷。",
    )
    add_body(doc, "2．我方承诺在投标有效期内不修改、撤销投标文件。")
    add_body(doc, f"3．投标保证金额为{facts.guarantee}，实际形式及凭证为{PENDING}。")
    add_body(doc, f"4．投标有效期响应招标文件要求：{facts.validity}。")
    add_body(
        doc,
        f"5．如中标，我方将按约签订合同并在{facts.duration}内完成，质量达到“{facts.quality}”，"
        "按规定提交履约保证并履行合同义务。",
    )
    add_body(doc, "6．我方声明所递交资料完整、真实、准确，接受依法核验。")
    add_body(doc, f"投标人/法定代表人或代理人/日期：{PENDING}")

    _heading(doc, "三、投标函附录")
    add_table(
        doc,
        ["序号", "条款名称", "约定内容", "响应"],
        [
            ["1", "投标范围", facts.scope, "响应"],
            ["2", "项目负责人", PENDING, PENDING],
            ["3", "工期", facts.duration, "响应"],
            ["4", "质量", facts.quality, "响应"],
            ["5", "分包", "以招标文件确认内容为准", PENDING],
            ["6", "技术标准", "响应招标文件要求", "响应"],
        ],
        [600, 1800, 5380, 1400],
        8.5,
    )


def add_identity_and_guarantee(doc: DocumentType, facts: ProjectFacts) -> None:
    _heading(doc, "四、法定代表人身份证明")
    add_table(
        doc,
        ["项目", "填写内容"],
        [[field, PENDING] for field in (
            "投标人名称", "单位性质", "地址", "成立时间及经营期限",
            "法定代表人身份信息", "证明材料",
        )],
        [2600, 6580],
    )
    _heading(doc, "五、授权委托书（如适用）")
    add_body(
        doc,
        f"本人{PENDING}系{PENDING}的法定代表人，现委托{PENDING}办理{facts.project_name}投标相关事宜。"
        f"委托期限、权限、身份证明及签章：{PENDING}。",
    )
    _heading(doc, "六、投标保证")
    _notice(doc, "仅保留实际采用且符合招标文件要求的保证形式，并附有效凭证。")
    add_table(
        doc,
        ["项目", "内容"],
        [
            ["保证金额", facts.guarantee], ["保证形式", PENDING],
            ["凭证编号", PENDING], ["有效期", facts.validity], ["证明材料", ATTACH],
        ],
        [2600, 6580],
    )
    _heading(doc, "七、工程结算款支付账户")
    add_table(
        doc,
        ["项目", "内容"],
        [["开户银行", PENDING], ["账户名称", PENDING], ["账号", PENDING], ["账户证明", ATTACH]],
        [2600, 6580],
    )


def add_commitment_and_business(doc: DocumentType, facts: ProjectFacts) -> None:
    _heading(doc, "八、投标人承诺函")
    add_body(doc, f"致：{facts.tenderer}")
    for index, item in enumerate((
        "投标文件及所附资料完整、真实、合法、有效。",
        f"投标范围响应“{facts.scope}”，工期响应{facts.duration}，质量不低于“{facts.quality}”。",
        "权利义务、技术标准、人员履职和分包安排均响应招标文件确认内容。",
        "不存在招标文件规定的限制投标情形，不隐瞒、不伪造相关信息。",
    ), 1):
        add_body(doc, f"{index}．{item}")
    add_body(doc, f"投标人/法定代表人/日期：{PENDING}")

    _heading(doc, "九、已标价工程量清单")
    _notice(doc, "必须导入依据工程量清单、最高投标限价及计价要求编制的真实报价文件；本底稿不生成报价。")
    _heading(doc, "十、商务部分")
    add_table(
        doc,
        ["评分或审查项", "已确认要求", "自评", "证明"],
        [[item, "以第三章及已确认条款为准", PENDING, ATTACH] for item in (
            "企业类似业绩", "项目负责人业绩", "信用评价", "奖项或其他加分项",
        )],
        [1900, 4100, 1200, 1980],
        8.5,
    )
    _heading(doc, "商务资料明细", 2)
    add_table(
        doc,
        ["字段", "填写内容"],
        [[field, PENDING] for field in (
            "合同名称及所在地", "发包人及联系方式", "合同价与规模指标",
            "开工、完工及验收日期", "承担工作与质量", "人员任职",
            "平台查询路径及证明材料",
        )],
        [3000, 6180],
    )


def add_qualification(doc: DocumentType) -> None:
    _heading(doc, "十一、拟分包项目情况表")
    add_body(doc, f"是否允许分包、拟分包范围及分包人资格：{PENDING}。必须与已确认招标条款保持一致。")
    _heading(doc, "十二、资格审查等资料")
    add_table(
        doc,
        ["项目", "内容"],
        [[field, PENDING] for field in (
            "投标人名称及统一社会信用代码", "注册地址及联系方式", "法定代表人和技术负责人",
            "营业执照、资质与安全生产许可", "开户银行及账号", "项目管理机构",
            "资格业绩与平台查询", "其他资格材料",
        )],
        [3200, 5980],
    )


def add_commercial_section(doc: DocumentType, facts: ProjectFacts) -> None:
    add_contents(doc)
    add_bid_documents(doc, facts)
    add_identity_and_guarantee(doc, facts)
    add_commitment_and_business(doc, facts)
    add_qualification(doc)


__all__ = ["PENDING", "add_commercial_section"]
