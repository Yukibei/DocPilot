"""钢结构 CAD 解析的稳定数据契约。"""
from __future__ import annotations

from typing import Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field


AxisType: TypeAlias = Literal["horizontal", "vertical", "unknown"]
SteelMemberType: TypeAlias = Literal[
    "column",
    "beam",
    "purlin",
    "brace",
    "steel_plate",
    "steel_frame",
    "unknown",
]


class CadCoordinate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    x: float
    y: float


class CadBounds(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    min_x: float
    min_y: float
    max_x: float
    max_y: float


class CadEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_filename: str
    layout: str
    layer: str
    handle: str
    entity_type: str
    x: float
    y: float


class CadTextEvidence(CadEvidence):
    text: str


class SteelTitleField(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: Literal["drawing_title", "drawing_number", "project_name", "other"]
    value: str
    evidence: CadTextEvidence


class SteelAxis(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    axis_id: str
    axis_type: AxisType
    label: str | None = None
    coordinate: float | None = None
    start: CadCoordinate
    end: CadCoordinate
    bounds: CadBounds
    evidence: CadEvidence


class SteelAxisGroup(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    group_id: str
    source_filename: str
    layout: str
    axis_ids: tuple[str, ...]
    horizontal_axis_ids: tuple[str, ...]
    vertical_axis_ids: tuple[str, ...]
    labels: tuple[str, ...]
    bounds: CadBounds
    drawing_title: str | None = None
    drawing_number: str | None = None


class SteelMemberCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate_id: str
    member_type: SteelMemberType
    label: str | None = None
    section: str | None = None
    points: tuple[CadCoordinate, ...]
    bounds: CadBounds
    evidence: CadEvidence
    confidence: float = Field(ge=0, le=1)


class SteelMember(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    member_id: str
    member_type: SteelMemberType
    source_filename: str
    layout: str
    labels: tuple[str, ...]
    section: str | None = None
    layers: tuple[str, ...]
    bounds: CadBounds
    candidate_ids: tuple[str, ...]
    evidence: tuple[CadEvidence, ...]
    entity_count: int = Field(ge=1)
    confidence: float = Field(ge=0, le=1)


class SteelDimension(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    dimension_type: Literal["linear", "aligned", "angular", "unknown"]
    value_text: str | None = None
    evidence: CadEvidence


class SteelWeld(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    weld_type: str
    symbol_text: str | None = None
    evidence: CadEvidence


class SteelMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    material_text: str
    grade: str | None = None
    evidence: CadTextEvidence


class SteelCadReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: Literal["steel_structure"] = "steel_structure"
    schema_version: Literal["2.0"] = "2.0"
    parser_version: str = "steel-dxf-0.2"
    source_filenames: tuple[str, ...]
    source_file_count: int = Field(ge=0)
    title_fields: tuple[SteelTitleField, ...]
    axes: tuple[SteelAxis, ...]
    axis_groups: tuple[SteelAxisGroup, ...]
    member_candidates: tuple[SteelMemberCandidate, ...]
    members: tuple[SteelMember, ...]
    dimensions: tuple[SteelDimension, ...]
    welds: tuple[SteelWeld, ...]
    materials: tuple[SteelMaterial, ...]
    annotation_artifacts: tuple[str, ...]
    artifacts: tuple[str, ...]
    warnings: tuple[str, ...]


__all__ = [
    "AxisType",
    "CadBounds",
    "CadCoordinate",
    "CadEvidence",
    "CadTextEvidence",
    "SteelAxis",
    "SteelAxisGroup",
    "SteelCadReport",
    "SteelDimension",
    "SteelMaterial",
    "SteelMember",
    "SteelMemberCandidate",
    "SteelMemberType",
    "SteelTitleField",
    "SteelWeld",
]
