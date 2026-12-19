"""在当前项目内完成 DWG/DXF 到钢构语义报告的适配。"""
from __future__ import annotations

import asyncio
import csv
import os
import shutil
import subprocess
from pathlib import Path

from app.config import settings
from app.modules.knowledge.cad.contracts import SteelCadReport
from app.modules.knowledge.cad.dxf_reader import read_dxf
from app.modules.knowledge.cad.steel_parser import build_report


class CadAdapter:
    async def analyze(self, source_path: Path, workspace: Path) -> SteelCadReport:
        return await self.analyze_many((source_path,), workspace)

    async def analyze_many(
        self,
        source_paths: tuple[Path, ...],
        workspace: Path,
    ) -> SteelCadReport:
        resolved_sources = tuple(path.resolve(strict=True) for path in source_paths)
        resolved_workspace = workspace.resolve()
        dxf_paths = await asyncio.to_thread(
            self._prepare_dxf,
            resolved_sources,
            resolved_workspace,
        )
        drawings = tuple(await asyncio.gather(*(asyncio.to_thread(read_dxf, str(path)) for path in dxf_paths)))
        artifact_dir = resolved_workspace / "cad-output"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact_names = (
            "steel_result.json",
            "steel_members.csv",
            "steel_member_annotations.csv",
            "steel_axis_annotations.csv",
        )
        annotation_artifacts = artifact_names[2:]
        report = build_report(drawings, artifact_names, annotation_artifacts)
        self._write_artifacts(report, artifact_dir)
        return report

    @staticmethod
    def _prepare_dxf(source_paths: tuple[Path, ...], workspace: Path) -> tuple[Path, ...]:
        input_dir = workspace / "cad-input"
        dxf_dir = workspace / "cad-dxf"
        input_dir.mkdir(parents=True, exist_ok=True)
        dxf_dir.mkdir(parents=True, exist_ok=True)
        has_dwg = False
        for source_path in source_paths:
            suffix = source_path.suffix.lower()
            if suffix == ".dxf":
                shutil.copyfile(source_path, dxf_dir / source_path.name)
            elif suffix == ".dwg":
                has_dwg = True
                shutil.copyfile(source_path, input_dir / source_path.name)
            else:
                raise ValueError("CAD 解析仅支持 DWG 或 DXF")
        if has_dwg:
            converter = _converter_path()
            completed = subprocess.run(
                [str(converter), str(input_dir), str(dxf_dir), "ACAD2013", "DXF", "0", "1", "*.DWG"],
                cwd=converter.parent,
                capture_output=True,
                text=True,
                timeout=settings.cad_conversion_timeout_seconds,
            )
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "未知错误")[-1200:]
                raise RuntimeError(f"DWG 转 DXF 失败：{detail}")
        paths = tuple(sorted(dxf_dir.glob("*.dxf")))
        if not paths:
            raise RuntimeError("DWG 转换完成但未生成 DXF 文件")
        return paths

    @staticmethod
    def _write_artifacts(report: SteelCadReport, artifact_dir: Path) -> None:
        (artifact_dir / "steel_result.json").write_text(
            report.model_dump_json(indent=2), encoding="utf-8"
        )
        with (artifact_dir / "steel_members.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow([
                "逻辑构件编号", "构件类型", "标签集合", "截面", "文件", "布局",
                "图层集合", "原始实体数", "原始候选编号", "边界最小X", "边界最小Y",
                "边界最大X", "边界最大Y", "聚合置信度",
            ])
            for member in report.members:
                writer.writerow([
                    member.member_id,
                    member.member_type,
                    " | ".join(member.labels),
                    member.section or "",
                    member.source_filename,
                    member.layout,
                    " | ".join(member.layers),
                    member.entity_count,
                    " | ".join(member.candidate_ids),
                    member.bounds.min_x,
                    member.bounds.min_y,
                    member.bounds.max_x,
                    member.bounds.max_y,
                    member.confidence,
                ])
        _write_member_annotations(report, artifact_dir / "steel_member_annotations.csv")
        _write_axis_annotations(report, artifact_dir / "steel_axis_annotations.csv")


def _write_member_annotations(report: SteelCadReport, path: Path) -> None:
    member_by_candidate = {
        candidate_id: member.member_id
        for member in report.members
        for candidate_id in member.candidate_ids
    }
    member_type_by_id = {member.member_id: member.member_type for member in report.members}
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "候选编号", "预测逻辑构件编号", "预测构件类型", "预测标签", "预测截面",
            "文件", "布局", "图层", "句柄", "X", "Y", "人工逻辑构件编号",
            "人工构件类型", "人工标签", "人工截面", "是否有效", "审核人", "备注",
        ])
        for candidate in report.member_candidates:
            evidence = candidate.evidence
            predicted_member_id = member_by_candidate.get(candidate.candidate_id, "")
            writer.writerow([
                candidate.candidate_id,
                predicted_member_id,
                member_type_by_id.get(predicted_member_id, candidate.member_type),
                candidate.label or "",
                candidate.section or "",
                evidence.source_filename,
                evidence.layout,
                evidence.layer,
                evidence.handle,
                evidence.x,
                evidence.y,
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ])


def _write_axis_annotations(report: SteelCadReport, path: Path) -> None:
    group_by_axis = {
        axis_id: group
        for group in report.axis_groups
        for axis_id in group.axis_ids
    }
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "轴线编号", "预测轴网组编号", "方向", "预测轴号", "坐标", "文件", "布局",
            "图层", "句柄", "起点X", "起点Y", "终点X", "终点Y", "图名", "图号",
            "人工轴网组编号", "人工方向", "人工轴号", "是否有效", "审核人", "备注",
        ])
        for axis in report.axes:
            evidence = axis.evidence
            group = group_by_axis.get(axis.axis_id)
            writer.writerow([
                axis.axis_id,
                group.group_id if group else "",
                axis.axis_type,
                axis.label or "",
                axis.coordinate if axis.coordinate is not None else "",
                evidence.source_filename,
                evidence.layout,
                evidence.layer,
                evidence.handle,
                axis.start.x,
                axis.start.y,
                axis.end.x,
                axis.end.y,
                group.drawing_title if group else "",
                group.drawing_number if group else "",
                "",
                "",
                "",
                "",
                "",
                "",
            ])


def _converter_path() -> Path:
    configured = os.getenv("CAD_ODA_CONVERTER") or settings.cad_oda_converter
    if configured:
        path = Path(configured)
        if path.is_file():
            return path
        raise FileNotFoundError(f"CAD_ODA_CONVERTER 不存在：{path}")
    for name in ("ODAFileConverter.exe", "ODAFileConverter"):
        found = shutil.which(name)
        if found:
            return Path(found)
    raise FileNotFoundError("未找到 ODAFileConverter，请配置 CAD_ODA_CONVERTER")


__all__ = ["CadAdapter"]
