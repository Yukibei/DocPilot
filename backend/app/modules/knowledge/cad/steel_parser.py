"""钢结构图纸的确定性首版语义提取。"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable

from app.modules.knowledge.cad.contracts import (
    CadBounds,
    CadCoordinate,
    CadEvidence,
    CadTextEvidence,
    SteelAxis,
    SteelCadReport,
    SteelDimension,
    SteelMaterial,
    SteelMember,
    SteelMemberCandidate,
    SteelTitleField,
    SteelWeld,
)
from app.modules.knowledge.cad.dxf_reader import (
    DxfDrawing,
    DxfGeometryRecord,
    DxfTextRecord,
)
from app.modules.knowledge.cad.spatial.grouping import aggregate_members, group_axes


_GRADE_RE = re.compile(r"Q(?:235|355|390|420|460)[A-Z]?", re.IGNORECASE)
_SECTION_RE = re.compile(
    r"(?:H[WN]?|C|Z)\s*\d+(?:\s*[x×*]\s*\d+){1,3}",
    re.IGNORECASE,
)
_AXIS_RE = re.compile(r"^[A-Z]{1,3}$|^\d{1,3}$", re.IGNORECASE)
_MEMBER_LABEL_RE = re.compile(
    r"(?:GZ|GL|KZ|KL|ZC|XC|LT|CG|XG|HJ)\s*[-_]?\s*\d+[A-Z0-9-]*",
    re.IGNORECASE,
)
_LAYER_MEMBER_TYPES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("column", "柱", "colu"), "column"),
    (("beam", "梁", "girder"), "beam"),
    (("purlin", "檩", "girt"), "purlin"),
    (("brace", "支撑", "撑杆", "系杆"), "brace"),
    (("plate", "钢板", "加劲"), "steel_plate"),
    (("frame", "框架"), "steel_frame"),
)


def _norm(value: str) -> str:
    return value.strip().casefold()


def _point(record: DxfGeometryRecord) -> tuple[float, float]:
    point = record.points[0]
    return point.x, point.y


def _coordinates(record: DxfGeometryRecord) -> tuple[CadCoordinate, ...]:
    return tuple(CadCoordinate(x=point.x, y=point.y) for point in record.points)


def _bounds(record: DxfGeometryRecord) -> CadBounds:
    xs = [point.x for point in record.points]
    ys = [point.y for point in record.points]
    return CadBounds(min_x=min(xs), min_y=min(ys), max_x=max(xs), max_y=max(ys))


def _evidence(record: DxfGeometryRecord) -> CadEvidence:
    x, y = _point(record) if record.points else (0.0, 0.0)
    return CadEvidence(
        source_filename=record.source_filename,
        layout=record.layout,
        layer=record.layer,
        handle=record.handle,
        entity_type=record.entity_type,
        x=x,
        y=y,
    )


def _text_evidence(record: DxfTextRecord) -> CadTextEvidence:
    return CadTextEvidence(
        source_filename=record.source_filename,
        layout=record.layout,
        layer=record.layer,
        handle=record.handle,
        entity_type=record.entity_type,
        x=record.point.x,
        y=record.point.y,
        text=record.text,
    )


def _nearest_text(
    record: DxfGeometryRecord,
    texts: Iterable[DxfTextRecord],
    maximum_distance: float = 500,
) -> DxfTextRecord | None:
    if not record.points:
        return None
    x, y = _point(record)
    candidates = [
        text
        for text in texts
        if text.source_filename == record.source_filename and text.layout == record.layout
    ]
    nearest = min(
        candidates,
        key=lambda text: math.hypot(text.point.x - x, text.point.y - y),
        default=None,
    )
    if nearest is None or math.hypot(nearest.point.x - x, nearest.point.y - y) > maximum_distance:
        return None
    return nearest


def _member_type(layer: str) -> str | None:
    normalized = _norm(layer)
    for patterns, member_type in _LAYER_MEMBER_TYPES:
        if any(pattern in normalized for pattern in patterns):
            return member_type
    return None


def _title_fields(drawing: DxfDrawing) -> list[SteelTitleField]:
    fields: list[SteelTitleField] = []
    for text in drawing.texts:
        layer = _norm(text.layer)
        normalized = layer + _norm(text.text)
        if not any(token in normalized for token in ("title", "图名", "图号", "工程名称")):
            continue
        if "图号" in layer or "drawing_number" in layer:
            key = "drawing_number"
        elif "图名" in layer:
            key = "drawing_title"
        elif "工程名称" in layer or "project" in layer:
            key = "project_name"
        else:
            key = "other"
        fields.append(SteelTitleField(key=key, value=text.text, evidence=_text_evidence(text)))
    return fields


def _axes(drawing: DxfDrawing) -> list[SteelAxis]:
    axes: list[SteelAxis] = []
    for index, record in enumerate(drawing.geometries, start=1):
        layer = _norm(record.layer)
        if "axis" not in layer and "轴网" not in layer and "钢框架轴线" not in layer:
            continue
        if record.entity_type not in {"LINE", "LWPOLYLINE", "POLYLINE"} or len(record.points) < 2:
            continue
        first = record.points[0]
        last = record.points[-1]
        if abs(last.x - first.x) >= abs(last.y - first.y):
            axis_type = "horizontal"
            coordinate = (first.y + last.y) / 2
        else:
            axis_type = "vertical"
            coordinate = (first.x + last.x) / 2
        label_record = _nearest_text(record, drawing.texts)
        label = label_record.text if label_record and _AXIS_RE.match(label_record.text) else None
        axis = SteelAxis(
            axis_id=f"{drawing.source_filename}:{record.handle or index}",
            axis_type=axis_type,
            label=label,
            coordinate=coordinate,
            start=CadCoordinate(x=first.x, y=first.y),
            end=CadCoordinate(x=last.x, y=last.y),
            bounds=_bounds(record),
            evidence=_evidence(record),
        )
        axes.append(axis)
    return axes


def _member_candidates(drawing: DxfDrawing) -> list[SteelMemberCandidate]:
    candidates: list[SteelMemberCandidate] = []
    label_texts = tuple(text for text in drawing.texts if _MEMBER_LABEL_RE.search(text.text))
    section_texts = tuple(text for text in drawing.texts if _SECTION_RE.search(text.text))
    for index, record in enumerate(drawing.geometries, start=1):
        member_type = _member_type(record.layer)
        if member_type is None or record.entity_type == "DIMENSION":
            continue
        label_record = _nearest_text(record, label_texts, maximum_distance=10_000)
        section_record = _nearest_text(record, section_texts, maximum_distance=10_000)
        label = label_record.text if label_record else None
        section_match = _SECTION_RE.search(section_record.text if section_record else "")
        section = section_match.group(0) if section_match else None
        confidence = 0.92 if any(ord(char) > 127 for char in record.layer) else 0.82
        candidates.append(
            SteelMemberCandidate(
                candidate_id=f"{drawing.source_filename}:{record.handle or index}",
                member_type=member_type,
                label=label,
                section=section,
                points=_coordinates(record),
                bounds=_bounds(record),
                evidence=_evidence(record),
                confidence=confidence,
            )
        )
    return candidates


def _dimensions(drawing: DxfDrawing) -> list[SteelDimension]:
    return [
        SteelDimension(
            dimension_type="linear" if record.entity_type == "DIMENSION" else "unknown",
            value_text=record.text,
            evidence=_evidence(record),
        )
        for record in drawing.geometries
        if record.entity_type == "DIMENSION"
    ]


def _welds(drawing: DxfDrawing) -> list[SteelWeld]:
    result: list[SteelWeld] = []
    for text in drawing.texts:
        if "焊" not in text.layer and "焊" not in text.text and "weld" not in _norm(text.layer):
            continue
        result.append(SteelWeld(weld_type="weld_annotation", symbol_text=text.text, evidence=_text_evidence(text)))
    for record in drawing.geometries:
        if "焊" not in record.layer and "weld" not in _norm(record.layer):
            continue
        result.append(
            SteelWeld(
                weld_type="weld_symbol",
                symbol_text=record.text,
                evidence=_evidence(record),
            )
        )
    return result


def _materials(drawing: DxfDrawing) -> list[SteelMaterial]:
    result: list[SteelMaterial] = []
    for text in drawing.texts:
        grade = _GRADE_RE.search(text.text)
        normalized = _norm(text.text + text.layer)
        if grade is None and not any(token in normalized for token in ("材料", "钢材", "型钢", "焊条")):
            continue
        result.append(
            SteelMaterial(
                material_text=text.text,
                grade=grade.group(0).upper() if grade else None,
                evidence=_text_evidence(text),
            )
        )
    return result


def build_report(
    drawings: tuple[DxfDrawing, ...],
    artifacts: tuple[str, ...],
    annotation_artifacts: tuple[str, ...],
) -> SteelCadReport:
    titles = [item for drawing in drawings for item in _title_fields(drawing)]
    axes = [item for drawing in drawings for item in _axes(drawing)]
    member_candidates = [item for drawing in drawings for item in _member_candidates(drawing)]
    members = aggregate_members(tuple(member_candidates))
    axis_groups = group_axes(tuple(axes), tuple(titles))
    dimensions = [item for drawing in drawings for item in _dimensions(drawing)]
    welds = [item for drawing in drawings for item in _welds(drawing)]
    materials = [item for drawing in drawings for item in _materials(drawing)]
    warnings = [
        f"{drawing.source_filename} 解析审计发现 {drawing.auditor_errors} 个问题"
        for drawing in drawings
        if drawing.auditor_errors
    ]
    grouped_axis_ids = {
        axis_id
        for group in axis_groups
        for axis_id in group.axis_ids
    }
    ungrouped_axis_count = len(axes) - len(grouped_axis_ids)
    if ungrouped_axis_count:
        warnings.append(
            f"{ungrouped_axis_count} 条轴线候选未形成横纵相交轴网，已保留在人工标注模板"
        )
    return SteelCadReport(
        source_filenames=tuple(drawing.source_filename for drawing in drawings),
        source_file_count=len(drawings),
        title_fields=tuple(titles),
        axes=tuple(axes),
        axis_groups=axis_groups,
        member_candidates=tuple(member_candidates),
        members=members,
        dimensions=tuple(dimensions),
        welds=tuple(welds),
        materials=tuple(materials),
        annotation_artifacts=annotation_artifacts,
        artifacts=artifacts,
        warnings=tuple(warnings),
    )


__all__ = ["build_report"]
