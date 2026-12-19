"""施工组织设计技术附表占位结构。"""
from __future__ import annotations

from docx.document import Document as DocumentType
from docx.shared import Pt

from app.modules.tenders.generation.styles import add_body, add_table


def _heading(doc: DocumentType, text: str) -> None:
    paragraph = doc.add_heading(text, level=2)
    paragraph.paragraph_format.space_before = Pt(6)
    paragraph.paragraph_format.space_after = Pt(3)


def add_appendices(doc: DocumentType) -> None:
    doc.add_heading("技术附表", level=1)
    _heading(doc, "附件一：主要施工设备表")
    add_table(
        doc,
        ["设备名称", "规格型号", "数量", "用途", "来源及状态"],
        [["【待填写】"] * 5],
        [2100, 1800, 1000, 2500, 1780],
        8.5,
    )
    _heading(doc, "附件二：试验和检测仪器设备表")
    add_table(
        doc,
        ["仪器名称", "规格型号", "数量", "检测用途", "校准状态"],
        [["【待填写】"] * 5],
        [2100, 1700, 1000, 2780, 1600],
        8.5,
    )
    _heading(doc, "附件三：劳动力计划表")
    add_table(
        doc,
        ["工种", "准备期", "主体前期", "主体高峰", "收尾期"],
        [["【待填写】"] * 5],
        [2500, 1670, 1670, 1670, 1670],
        8.5,
    )
    _heading(doc, "附件四：施工进度计划")
    add_body(doc, "【待依据合同工期、实际开工日期、工程量及资源测算插入网络图或横道图，并标识关键线路。】")
    _heading(doc, "附件五：施工总平面图")
    add_body(doc, "【待依据图纸、现场调查和批准临时用地绘制，并按明标或暗标要求处理图签。】")
    _heading(doc, "附件六：临时用地表")
    add_table(
        doc,
        ["用途", "面积", "位置", "需用时间", "审批状态"],
        [["【待填写】"] * 5],
        [1900, 1400, 2680, 1600, 1600],
        8.5,
    )


__all__ = ["add_appendices"]
