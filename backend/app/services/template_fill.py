"""Word 模板填充服务。"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable

from docxtpl import DocxTemplate
from mailmerge import MailMerge
from pydantic import JsonValue

from app.models.api import (
    DetectedTemplateEngine,
    TemplateDetectResult,
    TemplateEngine,
    TemplateField,
)


class TemplateFillError(Exception):
    """模板检测或渲染失败。"""


def detect_template(path: Path, file_id: str, version: int) -> TemplateDetectResult:
    jinja_fields = _detect_jinja_fields(path)
    merge_fields = _detect_mailmerge_fields(path)
    engine = _detected_engine(jinja_fields, merge_fields)
    fields = [
        TemplateField(name=name, source="jinja")
        for name in sorted(jinja_fields)
    ] + [
        TemplateField(name=name, source="mailmerge")
        for name in sorted(merge_fields)
    ]
    return TemplateDetectResult(
        file_id=file_id,
        version=version,
        engine=engine,
        fields=fields,
    )


def render_template(
    template_path: Path,
    output_path: Path,
    data: dict[str, JsonValue],
    engine: TemplateEngine = "auto",
) -> TemplateEngine:
    selected = _select_engine(template_path, engine)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if selected == "docxtpl":
        _render_docxtpl(template_path, output_path, data)
        return selected
    if selected == "mailmerge":
        _render_mailmerge(template_path, output_path, data)
        return selected
    with TemporaryDirectory(prefix="docpilot_tpl_") as tmp:
        intermediate = Path(tmp) / "jinja.docx"
        _render_docxtpl(template_path, intermediate, data)
        _render_mailmerge(intermediate, output_path, data)
    return "mixed"


def make_docx_name(name: str | None, default_stem: str) -> str:
    raw = (name or f"{default_stem}.docx").strip() or f"{default_stem}.docx"
    safe = Path(raw).name.replace("/", "_").replace("\\", "_")
    stem = Path(safe).stem or default_stem
    return f"{stem}.docx"


def unique_names(items: Iterable[str]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for name in items:
        stem = Path(name).stem
        suffix = Path(name).suffix or ".docx"
        candidate = name
        count = seen.get(candidate, 0)
        while candidate in seen:
            count += 1
            candidate = f"{stem}_{count}{suffix}"
        seen[name] = seen.get(name, 0) + 1
        seen[candidate] = 1
        result.append(candidate)
    return result


def build_batch_zip(
    template_path: Path,
    zip_path: Path,
    rows: list[tuple[str, dict[str, JsonValue]]],
    engine: TemplateEngine,
) -> TemplateEngine:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    selected = _select_engine(template_path, engine)
    with TemporaryDirectory(prefix="docpilot_tpl_batch_") as tmp:
        tmp_dir = Path(tmp)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, data in rows:
                out_path = tmp_dir / name
                render_template(template_path, out_path, data, selected)
                zf.write(out_path, arcname=name)
    return selected


def _select_engine(template_path: Path, requested: TemplateEngine) -> TemplateEngine:
    if requested != "auto":
        return requested
    detected = detect_template(template_path, "", 1)
    if detected.engine == "plain":
        raise TemplateFillError("未检测到可填充字段，请检查模板占位符")
    return detected.engine


def _detected_engine(
    jinja_fields: set[str],
    merge_fields: set[str],
) -> DetectedTemplateEngine:
    if jinja_fields and merge_fields:
        return "mixed"
    if jinja_fields:
        return "docxtpl"
    if merge_fields:
        return "mailmerge"
    return "plain"


def _detect_jinja_fields(path: Path) -> set[str]:
    fields: set[str] = set()
    try:
        fields.update(DocxTemplate(str(path)).get_undeclared_template_variables())
    except Exception:
        fields.update(_regex_jinja_fields(path))
    return {f for f in fields if f}


def _regex_jinja_fields(path: Path) -> set[str]:
    text = "\n".join(_word_xml_parts(path))
    return set(re.findall(r"{{\s*([a-zA-Z_][\w.]*)\s*}}", text))


def _detect_mailmerge_fields(path: Path) -> set[str]:
    try:
        doc = MailMerge(str(path))
    except Exception:
        return set()
    try:
        return {f for f in doc.get_merge_fields() if f}
    finally:
        doc.close()


def _render_docxtpl(
    template_path: Path,
    output_path: Path,
    data: dict[str, JsonValue],
) -> None:
    try:
        doc = DocxTemplate(str(template_path))
        doc.render(data)
        doc.save(str(output_path))
    except Exception as exc:
        raise TemplateFillError(f"docxtpl 渲染失败: {exc}") from exc


def _render_mailmerge(
    template_path: Path,
    output_path: Path,
    data: dict[str, JsonValue],
) -> None:
    doc = MailMerge(str(template_path))
    try:
        doc.merge(**{k: _merge_text(v) for k, v in data.items()})
        doc.write(str(output_path))
    except Exception as exc:
        raise TemplateFillError(f"mailmerge 渲染失败: {exc}") from exc
    finally:
        doc.close()


def _merge_text(value: JsonValue) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _word_xml_parts(path: Path) -> list[str]:
    try:
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.startswith("word/") and n.endswith(".xml")]
            return [zf.read(n).decode("utf-8", errors="ignore") for n in names]
    except (OSError, zipfile.BadZipFile):
        return []
