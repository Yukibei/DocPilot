"""把 DXF 实体读取为不依赖 ezdxf 对象的内部模型。"""
from __future__ import annotations

from typing import Literal

import ezdxf
from ezdxf import recover
from ezdxf.document import Drawing
from pydantic import BaseModel, ConfigDict


class CadPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    x: float
    y: float


class DxfTextRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_filename: str
    layout: str
    layer: str
    handle: str
    entity_type: str
    text: str
    point: CadPoint


class DxfGeometryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_filename: str
    layout: str
    layer: str
    handle: str
    entity_type: Literal[
        "LINE", "LWPOLYLINE", "POLYLINE", "INSERT", "CIRCLE", "DIMENSION"
    ]
    points: tuple[CadPoint, ...]
    text: str | None = None


class DxfDrawing(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_filename: str
    dxf_version: str
    texts: tuple[DxfTextRecord, ...]
    geometries: tuple[DxfGeometryRecord, ...]
    auditor_errors: int = 0


def _point(value: object) -> CadPoint | None:
    try:
        return CadPoint(x=float(value[0]), y=float(value[1]))  # type: ignore[index]
    except (IndexError, TypeError, ValueError):
        return None


def _text_value(entity: object) -> str:
    if getattr(entity, "dxftype", lambda: "")() == "MTEXT":
        return str(entity.plain_text()).strip()
    return str(getattr(getattr(entity, "dxf", object()), "text", "")).strip()


def _entity_text(entity: object) -> str | None:
    value = _text_value(entity)
    if getattr(entity, "dxftype", lambda: "")() == "DIMENSION" and value in {"", "<>"}:
        try:
            measurement = float(entity.get_measurement())
            return f"{measurement:g}"
        except (AttributeError, TypeError, ValueError):
            return None
    return value or None


def _polyline_points(entity: object) -> tuple[CadPoint, ...]:
    points: list[CadPoint] = []
    if getattr(entity, "dxftype", lambda: "")() == "LWPOLYLINE":
        for value in entity.get_points("xy"):
            point = _point(value)
            if point is not None:
                points.append(point)
    else:
        vertices = getattr(entity, "vertices", ())
        if callable(vertices):
            vertices = vertices()
        for vertex in vertices:
            point = _point(getattr(vertex.dxf, "location", None))
            if point is not None:
                points.append(point)
    return tuple(points)


def _geometry_points(entity: object) -> tuple[CadPoint, ...]:
    entity_type = getattr(entity, "dxftype", lambda: "")()
    dxf = getattr(entity, "dxf", object())
    if entity_type == "LINE":
        values = (_point(getattr(dxf, "start", None)), _point(getattr(dxf, "end", None)))
        return tuple(point for point in values if point is not None)
    if entity_type in {"LWPOLYLINE", "POLYLINE"}:
        return _polyline_points(entity)
    if entity_type in {"INSERT", "CIRCLE"}:
        point = _point(getattr(dxf, "insert", getattr(dxf, "center", None)))
        return (point,) if point is not None else ()
    if entity_type == "DIMENSION":
        point = _point(getattr(dxf, "defpoint", None))
        return (point,) if point is not None else ()
    return ()


def _record_text(filename: str, layout: str, entity: object) -> DxfTextRecord | None:
    entity_type = getattr(entity, "dxftype", lambda: "")()
    if entity_type not in {"TEXT", "MTEXT", "ATTRIB"}:
        return None
    text = _entity_text(entity)
    point = _point(getattr(getattr(entity, "dxf", object()), "insert", None))
    if not text or point is None:
        return None
    return DxfTextRecord(
        source_filename=filename,
        layout=layout,
        layer=str(getattr(getattr(entity, "dxf", object()), "layer", "")),
        handle=str(getattr(getattr(entity, "dxf", object()), "handle", "")),
        entity_type=entity_type,
        text=text,
        point=point,
    )


def _record_geometry(filename: str, layout: str, entity: object) -> DxfGeometryRecord | None:
    entity_type = getattr(entity, "dxftype", lambda: "")()
    supported = {"LINE", "LWPOLYLINE", "POLYLINE", "INSERT", "CIRCLE", "DIMENSION"}
    if entity_type not in supported:
        return None
    kind = entity_type
    points = _geometry_points(entity)
    if not points:
        return None
    dxf = getattr(entity, "dxf", object())
    return DxfGeometryRecord(
        source_filename=filename,
        layout=layout,
        layer=str(getattr(dxf, "layer", "")),
        handle=str(getattr(dxf, "handle", "")),
        entity_type=kind,
        points=points,
        text=_entity_text(entity) if kind == "DIMENSION" else None,
    )


def _read_document(path: str) -> tuple[Drawing, int]:
    try:
        document, auditor = recover.readfile(path)
        return document, len(auditor.errors)
    except Exception:
        return ezdxf.readfile(path), 0


def read_dxf(path: str) -> DxfDrawing:
    document, auditor_errors = _read_document(path)
    filename = path.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    texts: list[DxfTextRecord] = []
    geometries: list[DxfGeometryRecord] = []
    for layout in document.layouts:
        for entity in layout:
            text = _record_text(filename, layout.name, entity)
            if text is not None:
                texts.append(text)
            geometry = _record_geometry(filename, layout.name, entity)
            if geometry is not None:
                geometries.append(geometry)
            for attribute in getattr(entity, "attribs", ()):
                attribute_text = _record_text(filename, layout.name, attribute)
                if attribute_text is not None:
                    texts.append(attribute_text)
    return DxfDrawing(
        source_filename=filename,
        dxf_version=str(document.dxfversion),
        texts=tuple(texts),
        geometries=tuple(geometries),
        auditor_errors=auditor_errors,
    )


__all__ = ["CadPoint", "DxfDrawing", "DxfGeometryRecord", "DxfTextRecord", "read_dxf"]
