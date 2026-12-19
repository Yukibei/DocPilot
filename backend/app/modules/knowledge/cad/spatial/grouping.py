"""基于空间连通关系聚合钢构候选和轴网。"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from statistics import median
from typing import Literal

from shapely import LineString, Point, box
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from app.modules.knowledge.cad.contracts import (
    CadBounds,
    SteelAxis,
    SteelAxisGroup,
    SteelMember,
    SteelMemberCandidate,
    SteelTitleField,
)


class _DisjointSet:
    def __init__(self, size: int) -> None:
        self._parents = list(range(size))

    def find(self, item: int) -> int:
        parent = self._parents[item]
        if parent != item:
            self._parents[item] = self.find(parent)
        return self._parents[item]

    def union(self, left: int, right: int) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            self._parents[right_root] = left_root


def _components(
    shapes: Sequence[BaseGeometry],
    tolerance: float,
) -> tuple[tuple[int, ...], ...]:
    if not shapes:
        return ()
    disjoint_set = _DisjointSet(len(shapes))
    tree = STRtree(shapes)
    for index, shape in enumerate(shapes):
        search_area = shape.buffer(tolerance) if tolerance > 0 else shape
        for matched in tree.query(search_area, predicate="intersects"):
            other = int(matched)
            if other > index:
                disjoint_set.union(index, other)
    grouped: dict[int, list[int]] = defaultdict(list)
    for index in range(len(shapes)):
        grouped[disjoint_set.find(index)].append(index)
    return tuple(tuple(indices) for indices in grouped.values())


def _join_tolerance(shapes: Sequence[BaseGeometry], ratio: float) -> float:
    lengths = [shape.length for shape in shapes if shape.length > 0]
    if not lengths:
        return 1.0
    return max(0.01, min(5.0, median(lengths) * ratio))


def _member_shape(candidate: SteelMemberCandidate) -> BaseGeometry:
    coordinates = [(point.x, point.y) for point in candidate.points]
    return Point(coordinates[0]) if len(coordinates) == 1 else LineString(coordinates)


def _axis_shape(axis: SteelAxis) -> LineString:
    return LineString(((axis.start.x, axis.start.y), (axis.end.x, axis.end.y)))


def _combined_bounds(items: Sequence[CadBounds]) -> CadBounds:
    return CadBounds(
        min_x=min(item.min_x for item in items),
        min_y=min(item.min_y for item in items),
        max_x=max(item.max_x for item in items),
        max_y=max(item.max_y for item in items),
    )


def _most_common(values: Sequence[str | None]) -> str | None:
    normalized = [value.strip() for value in values if value and value.strip()]
    return Counter(normalized).most_common(1)[0][0] if normalized else None


def _aggregate_partition(
    candidates: Sequence[SteelMemberCandidate],
) -> tuple[tuple[SteelMemberCandidate, ...], ...]:
    shapes = tuple(_member_shape(candidate) for candidate in candidates)
    tolerance = _join_tolerance(shapes, ratio=0.002)
    return tuple(
        tuple(candidates[index] for index in component)
        for component in _components(shapes, tolerance)
    )


def aggregate_members(candidates: tuple[SteelMemberCandidate, ...]) -> tuple[SteelMember, ...]:
    partitions: dict[tuple[str, str, str, str], list[SteelMemberCandidate]] = defaultdict(list)
    for candidate in candidates:
        evidence = candidate.evidence
        key = (evidence.source_filename, evidence.layout, candidate.member_type, evidence.layer)
        partitions[key].append(candidate)

    groups: list[tuple[SteelMemberCandidate, ...]] = []
    for key in sorted(partitions):
        groups.extend(_aggregate_partition(partitions[key]))
    groups.sort(
        key=lambda group: (
            group[0].evidence.source_filename,
            group[0].evidence.layout,
            group[0].bounds.min_y,
            group[0].bounds.min_x,
        )
    )

    members: list[SteelMember] = []
    for index, group in enumerate(groups, start=1):
        first = group[0]
        labels = tuple(
            dict.fromkeys(
                item.label.strip()
                for item in group
                if item.label and item.label.strip()
            )
        )
        confidence = sum(item.confidence for item in group) / len(group)
        if len(group) > 1:
            confidence += 0.03
        if labels:
            confidence += 0.02
        if any(item.section for item in group):
            confidence += 0.03
        members.append(
            SteelMember(
                member_id=f"SM-{index:05d}",
                member_type=first.member_type,
                source_filename=first.evidence.source_filename,
                layout=first.evidence.layout,
                labels=labels,
                section=_most_common([item.section for item in group]),
                layers=tuple(dict.fromkeys(item.evidence.layer for item in group)),
                bounds=_combined_bounds([item.bounds for item in group]),
                candidate_ids=tuple(item.candidate_id for item in group),
                evidence=tuple(item.evidence for item in group),
                entity_count=len(group),
                confidence=min(confidence, 0.99),
            )
        )
    return tuple(members)


def _nearest_title(
    bounds: CadBounds,
    fields: Sequence[SteelTitleField],
    key: Literal["drawing_title", "drawing_number"],
) -> str | None:
    candidates = [field for field in fields if field.key == key]
    if not candidates:
        return None
    area = box(bounds.min_x, bounds.min_y, bounds.max_x, bounds.max_y)
    nearest = min(
        candidates,
        key=lambda field: Point(field.evidence.x, field.evidence.y).distance(area),
    )
    return nearest.value


def _build_axis_group(
    axes: Sequence[SteelAxis],
    fields: Sequence[SteelTitleField],
) -> SteelAxisGroup:
    first = axes[0]
    bounds = _combined_bounds([axis.bounds for axis in axes])
    scoped_fields = [
        field
        for field in fields
        if field.evidence.source_filename == first.evidence.source_filename
        and field.evidence.layout == first.evidence.layout
    ]
    return SteelAxisGroup(
        group_id="",
        source_filename=first.evidence.source_filename,
        layout=first.evidence.layout,
        axis_ids=tuple(axis.axis_id for axis in axes),
        horizontal_axis_ids=tuple(
            axis.axis_id for axis in axes if axis.axis_type == "horizontal"
        ),
        vertical_axis_ids=tuple(
            axis.axis_id for axis in axes if axis.axis_type == "vertical"
        ),
        labels=tuple(dict.fromkeys(axis.label for axis in axes if axis.label)),
        bounds=bounds,
        drawing_title=_nearest_title(bounds, scoped_fields, "drawing_title"),
        drawing_number=_nearest_title(bounds, scoped_fields, "drawing_number"),
    )


def _support_line(axes: Sequence[SteelAxis]) -> LineString:
    bounds = _combined_bounds([axis.bounds for axis in axes])
    coordinate = sum(axis.coordinate or 0 for axis in axes) / len(axes)
    if axes[0].axis_type == "horizontal":
        return LineString(((bounds.min_x, coordinate), (bounds.max_x, coordinate)))
    return LineString(((coordinate, bounds.min_y), (coordinate, bounds.max_y)))


def _axis_components(axes: Sequence[SteelAxis]) -> tuple[tuple[SteelAxis, ...], ...]:
    support_groups: dict[tuple[str, float], list[SteelAxis]] = defaultdict(list)
    for axis in axes:
        support_groups[(axis.axis_type, round(axis.coordinate or 0, 3))].append(axis)
    ordered_supports = [support_groups[key] for key in sorted(support_groups)]
    support_shapes = tuple(_support_line(support) for support in ordered_supports)
    tolerance = _join_tolerance(support_shapes, ratio=0.0005)

    groups: list[tuple[SteelAxis, ...]] = []
    for component in _components(support_shapes, tolerance):
        component_axes = tuple(
            axis
            for support_index in component
            for axis in ordered_supports[support_index]
        )
        orientations = {axis.axis_type for axis in component_axes}
        if {"horizontal", "vertical"}.issubset(orientations):
            groups.append(component_axes)
    return tuple(groups)


def _spatial_axis_partitions(
    axes: Sequence[SteelAxis],
) -> tuple[tuple[SteelAxis, ...], ...]:
    shapes = tuple(_axis_shape(axis) for axis in axes)
    lengths = [shape.length for shape in shapes if shape.length > 0]
    tolerance = median(lengths) * 3 if lengths else 1.0
    return tuple(
        tuple(axes[index] for index in component)
        for component in _components(shapes, tolerance)
    )


def group_axes(
    axes: tuple[SteelAxis, ...],
    title_fields: tuple[SteelTitleField, ...],
) -> tuple[SteelAxisGroup, ...]:
    partitions: dict[tuple[str, str], list[SteelAxis]] = defaultdict(list)
    for axis in axes:
        partitions[(axis.evidence.source_filename, axis.evidence.layout)].append(axis)

    groups: list[SteelAxisGroup] = []
    for key in sorted(partitions):
        for spatial_partition in _spatial_axis_partitions(partitions[key]):
            for component in _axis_components(spatial_partition):
                groups.append(_build_axis_group(component, title_fields))
    groups.sort(
        key=lambda group: (
            group.source_filename,
            group.layout,
            group.bounds.min_y,
            group.bounds.min_x,
        )
    )
    return tuple(
        group.model_copy(update={"group_id": f"AXG-{index:04d}"})
        for index, group in enumerate(groups, start=1)
    )


__all__ = ["aggregate_members", "group_axes"]
