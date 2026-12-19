"""招标源文件解析检查入口。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.modules.knowledge.intake.tender_parser import extract_requirements


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 Word/PDF 招标文件能否被要求解析器读取")
    parser.add_argument("--source", type=Path, required=True)
    arguments = parser.parse_args()
    source = arguments.source.expanduser().resolve()
    if source.is_dir():
        candidates = [
            path for path in source.iterdir()
            if path.is_file() and path.suffix.lower() in {".doc", ".docx", ".pdf"}
        ]
        if len(candidates) != 1:
            raise ValueError(f"目录中必须恰好有一个 Word/PDF 文件：{source}")
        source = candidates[0]
    if not source.is_file():
        raise FileNotFoundError(f"找不到源文档：{source}")
    requirements = extract_requirements(source)
    risks = sum(item.is_disqualifying for item in requirements)
    print(json.dumps({
        "source": str(source),
        "requirements": len(requirements),
        "disqualifying_risks": risks,
        "sample": [item.text for item in requirements[:3]],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
