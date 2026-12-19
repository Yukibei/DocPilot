"""迁移报告的原子 JSON 与中文 Markdown 输出。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from app.migrations.legacy_workspace.schemas import ImportReport


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _markdown(report: ImportReport) -> str:
    lines = [
        "# 旧工作区迁移报告", "",
        f"- 模式：{'预演（不写入）' if report.dry_run else '正式导入'}",
        f"- 新建文档：{report.created_documents}",
        f"- 新建版本：{report.created_versions}",
        f"- 跳过文档：{report.skipped_documents}",
        f"- 跳过版本：{report.skipped_versions}",
        f"- 损坏或缺失版本：{report.corrupt_versions}",
        f"- 缺少元数据会话：{report.missing_meta}",
        f"- 哈希冲突：{report.hash_conflicts}",
        f"- 未迁移对象：{report.unmigrated_count}", "",
    ]
    sections = (
        ("已导入", report.imported), ("已跳过", report.skipped),
        ("损坏或缺失", report.corrupt), ("缺少 meta", report.missing_meta_sessions),
        ("哈希冲突", report.conflicts),
    )
    for title, items in sections:
        lines.extend((f"## {title}", ""))
        lines.extend(f"- {item}" for item in items)
        if not items:
            lines.append("- 无")
        lines.append("")
    lines.extend(("## 未迁移对象", ""))
    lines.extend(f"- {item.category}：{item.path}（{item.count}）" for item in report.unmigrated)
    if not report.unmigrated:
        lines.append("- 无")
    return "\n".join(lines) + "\n"


def write_report(report: ImportReport, log_dir: Path) -> tuple[Path, Path]:
    json_path = log_dir / "legacy-import-report.json"
    markdown_path = log_dir / "legacy-import-report.md"
    _atomic_write(json_path, report.model_dump_json(indent=2))
    _atomic_write(markdown_path, _markdown(report))
    return json_path, markdown_path


__all__ = ["write_report"]
