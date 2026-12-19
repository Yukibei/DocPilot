"""钢构 CAD 解析的脚本入口。"""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.modules.knowledge.cad.adapter import CadAdapter


class CadCliArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_dir: Path
    workspace: Path
    converter: Path | None = None


def parse_arguments() -> CadCliArguments:
    parser = argparse.ArgumentParser(description="解析钢结构 DWG/DXF 样本")
    parser.add_argument("--input", required=True, help="包含 DWG/DXF 的目录")
    parser.add_argument("--workspace", required=True, help="解析工作目录")
    parser.add_argument("--converter", default="", help="ODAFileConverter.exe 路径")
    parsed = parser.parse_args()
    converter = Path(parsed.converter) if parsed.converter else None
    return CadCliArguments(
        input_dir=Path(parsed.input),
        workspace=Path(parsed.workspace),
        converter=converter,
    )


async def run(arguments: CadCliArguments) -> None:
    source_paths = tuple(
        sorted(
            path
            for path in arguments.input_dir.iterdir()
            if path.is_file() and path.suffix.lower() in {".dwg", ".dxf"}
        )
    )
    if not source_paths:
        raise FileNotFoundError(f"未在目录中找到 DWG/DXF：{arguments.input_dir}")
    if arguments.converter is not None:
        os.environ["CAD_ODA_CONVERTER"] = str(arguments.converter)
    report = await CadAdapter().analyze_many(source_paths, arguments.workspace)
    print(
        f"CAD parse completed: drawings={report.source_file_count} axes={len(report.axes)} "
        f"axis_groups={len(report.axis_groups)} member_candidates={len(report.member_candidates)} "
        f"members={len(report.members)} dimensions={len(report.dimensions)} "
        f"welds={len(report.welds)} materials={len(report.materials)}"
    )
    print(f"Output: {arguments.workspace / 'cad-output'}")


def main() -> None:
    asyncio.run(run(parse_arguments()))


if __name__ == "__main__":
    main()
