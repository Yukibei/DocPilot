"""公式插入操作。"""
from __future__ import annotations

from docx.oxml import OxmlElement

from app.services.formula import FormulaError, omml_from_latex
from app.services.execution.context import DocCtx
from app.services.execution.errors import ExecuteError
from app.services.execution.primitives import insert_at


def op_insert_formula(op, ctxs: dict[str, DocCtx]) -> None:
    ctx = ctxs[op.target.file_id]
    try:
        omml = omml_from_latex(op.latex, display=op.display)
    except FormulaError as exc:
        raise ExecuteError(f"LaTeX 公式转换失败: {exc}") from exc
    paragraph = OxmlElement("w:p")
    paragraph.append(omml)
    insert_at(ctx, op.target, [paragraph])
