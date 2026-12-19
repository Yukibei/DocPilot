"""LaTeX 公式到 Word OMML 的纯 Python 首切片转换。"""
from __future__ import annotations

from dataclasses import dataclass
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

MATHML_NS = "http://www.w3.org/1998/Math/MathML"


class FormulaError(ValueError):
    """公式转换失败。"""


@dataclass(frozen=True)
class Node:
    kind: str
    text: str = ""
    children: tuple["Node", ...] = ()


def omml_from_latex(latex: str, display: bool = False):
    mathml = latex_to_mathml(latex)
    return mathml_to_omml(mathml, display=display)


def latex_to_mathml(latex: str) -> str:
    parser = _LatexParser(latex)
    nodes = parser.parse()
    body = "".join(_node_to_mathml(node) for node in nodes)
    return f'<math xmlns="{MATHML_NS}"><mrow>{body}</mrow></math>'


def mathml_to_omml(mathml: str, display: bool = False):
    try:
        root = ElementTree.fromstring(mathml)
    except ElementTree.ParseError as exc:
        raise FormulaError(f"MathML 解析失败: {exc}") from exc
    inner = _mathml_children_to_omml(root)
    if not inner:
        raise FormulaError("公式转换后为空")
    if display:
        xml = f'<m:oMathPara {nsdecls("m")}><m:oMath>{inner}</m:oMath></m:oMathPara>'
    else:
        xml = f'<m:oMath {nsdecls("m")}>{inner}</m:oMath>'
    return parse_xml(xml)


class _LatexParser:
    def __init__(self, text: str):
        self.text = text.strip()
        self.pos = 0

    def parse(self) -> tuple[Node, ...]:
        if not self.text:
            raise FormulaError("LaTeX 公式为空")
        nodes = self._parse_sequence(stop=None)
        self._skip_spaces()
        if self.pos != len(self.text):
            raise FormulaError(f"LaTeX 解析停在非法位置: {self.text[self.pos:]}")
        return nodes

    def _parse_sequence(self, stop: str | None) -> tuple[Node, ...]:
        nodes: list[Node] = []
        while self.pos < len(self.text):
            if stop and self._peek() == stop:
                break
            if self._peek().isspace():
                self.pos += 1
                continue
            node = self._parse_atom()
            if self._peek_or_none() == "^":
                self.pos += 1
                sup = self._parse_superscript()
                node = Node("sup", children=(node, Node("group", children=sup)))
            nodes.append(node)
        if stop:
            if self._peek_or_none() != stop:
                raise FormulaError(f"LaTeX 缺少结束符 {stop}")
            self.pos += 1
        return tuple(nodes)

    def _parse_atom(self) -> Node:
        char = self._peek()
        if char == "{":
            return Node("group", children=self._parse_group())
        if char == "\\":
            return self._parse_command()
        if char in "}^":
            raise FormulaError(f"LaTeX 非法字符位置: {char}")
        self.pos += 1
        return Node(_token_kind(char), text=char)

    def _parse_command(self) -> Node:
        self.pos += 1
        name = self._read_command_name()
        if name == "frac":
            numerator = Node("group", children=self._parse_required_group(r"\frac 分子"))
            denominator = Node("group", children=self._parse_required_group(r"\frac 分母"))
            return Node("frac", children=(numerator, denominator))
        raise FormulaError(f"暂不支持 LaTeX 命令: \\{name}")

    def _parse_superscript(self) -> tuple[Node, ...]:
        if self._peek_or_none() == "{":
            return self._parse_group()
        return (self._parse_atom(),)

    def _parse_required_group(self, label: str) -> tuple[Node, ...]:
        self._skip_spaces()
        if self._peek_or_none() != "{":
            raise FormulaError(f"{label} 必须使用 {{...}}")
        return self._parse_group()

    def _parse_group(self) -> tuple[Node, ...]:
        if self._peek_or_none() != "{":
            raise FormulaError("LaTeX 需要分组 { ... }")
        self.pos += 1
        return self._parse_sequence(stop="}")

    def _read_command_name(self) -> str:
        start = self.pos
        while self.pos < len(self.text) and self.text[self.pos].isalpha():
            self.pos += 1
        if start == self.pos:
            raise FormulaError("反斜杠后缺少 LaTeX 命令名")
        return self.text[start:self.pos]

    def _skip_spaces(self) -> None:
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1

    def _peek(self) -> str:
        if self.pos >= len(self.text):
            raise FormulaError("LaTeX 意外结束")
        return self.text[self.pos]

    def _peek_or_none(self) -> str | None:
        return self.text[self.pos] if self.pos < len(self.text) else None


def _token_kind(char: str) -> str:
    if char.isalpha():
        return "mi"
    if char.isdigit():
        return "mn"
    return "mo"


def _node_to_mathml(node: Node) -> str:
    if node.kind in {"mi", "mn", "mo"}:
        return f"<{node.kind}>{escape(node.text)}</{node.kind}>"
    if node.kind == "group":
        return "<mrow>" + "".join(_node_to_mathml(child) for child in node.children) + "</mrow>"
    if node.kind == "frac":
        numerator, denominator = node.children
        return f"<mfrac>{_node_to_mathml(numerator)}{_node_to_mathml(denominator)}</mfrac>"
    if node.kind == "sup":
        base, sup = node.children
        return f"<msup>{_node_to_mathml(base)}{_node_to_mathml(sup)}</msup>"
    raise FormulaError(f"未知公式节点: {node.kind}")


def _mathml_children_to_omml(root) -> str:
    return "".join(_mathml_to_omml(child) for child in list(root))


def _mathml_to_omml(el) -> str:
    tag = _local_name(el.tag)
    if tag == "math":
        return _mathml_children_to_omml(el)
    if tag == "mrow":
        return _mathml_children_to_omml(el)
    if tag in {"mi", "mn", "mo"}:
        text = escape(el.text or "")
        return f"<m:r><m:t>{text}</m:t></m:r>"
    if tag == "mfrac":
        children = list(el)
        if len(children) < 2:
            raise FormulaError(r"\frac 转换失败：缺少分子或分母")
        num = _mathml_to_omml(children[0])
        den = _mathml_to_omml(children[1])
        return (
            '<m:f><m:fPr><m:type m:val="bar"/></m:fPr>'
            f"<m:num>{num}</m:num><m:den>{den}</m:den></m:f>"
        )
    if tag == "msup":
        children = list(el)
        if len(children) != 2:
            raise FormulaError("上标转换失败：msup 必须有 base 和 sup")
        return (
            "<m:sSup>"
            f"<m:e>{_mathml_to_omml(children[0])}</m:e>"
            f"<m:sup>{_mathml_to_omml(children[1])}</m:sup>"
            "</m:sSup>"
        )
    raise FormulaError(f"暂不支持 MathML 节点: {tag}")


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
