# backend/credit_library/services/template_typography.py
"""docx 段落排版回填:mammoth 输出语义 HTML(保留结构/加粗/下划线/表格),但丢弃字体/字号/对齐。

这里在 mammoth 产物上按"文本逐段匹配"回填源 docx 的直接排版——
text-align(CENTER/RIGHT/JUSTIFY)、font-family(w:rFonts eastAsia)、font-size(w:sz 半磅→pt),
写成对应 <p>/<hN> 的内联 style,使解析结果在编辑器/预览里呈现接近原 Word 的观感。

局限(诚实标注):
- 仅回填正文级段落;表格单元格内排版暂不回填(商务标评分表等留作后续)。
- 按规范化文本逐段匹配;mammoth 合并/改写段落文本的极端情况会跳过该段(不误伤)。
"""
import logging
import re

from docx import Document
from docx.oxml.ns import qn
from lxml import etree, html as lxml_html

logger = logging.getLogger(__name__)

_WS = re.compile(r"\s+")
_BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6"}


def _normalize(text: str) -> str:
    return _WS.sub("", text or "")


_JC_MAP = {"left": "left", "center": "center", "right": "right",
           "both": "justify", "distribute": "justify"}


def _paragraph_style(pa) -> str:
    """从 python-docx 段落提取内联排版样式串(空则返回 '')。

    覆盖:对齐(w:jc)、首行缩进(w:ind firstLineChars/firstLine)、行距(w:spacing line/lineRule)、
    段前段后(w:spacing before/after)、字体(w:rFonts eastAsia)、字号(w:sz 半磅→pt)。
    """
    tokens: list[str] = []
    p_pr = pa._p.find(qn("w:pPr"))

    def ppr_attr(tag: str, attr: str) -> str | None:
        if p_pr is None:
            return None
        e = p_pr.find(qn(tag))
        return e.get(qn(attr)) if e is not None else None

    # 对齐
    jc = ppr_attr("w:jc", "w:val")
    if jc and jc in _JC_MAP:
        tokens.append(f"text-align:{_JC_MAP[jc]}")
    # 首行缩进:优先 firstLineChars(1/100 字符→em),否则 firstLine(1/20 pt)
    first_line_chars = ppr_attr("w:ind", "w:firstLineChars")
    if first_line_chars:
        try:
            chars = int(first_line_chars) / 100.0
        except (TypeError, ValueError):
            chars = 0.0
        if chars:
            tokens.append(f"text-indent:{chars:g}em")
    else:
        first_line = ppr_attr("w:ind", "w:firstLine")
        if first_line:
            try:
                pt = int(first_line) / 20.0
            except (TypeError, ValueError):
                pt = 0.0
            if pt:
                tokens.append(f"text-indent:{pt:.0f}pt")
    # 行距:lineRule=auto 时 line 单位 1/240 行;exact/atLeast 时 1/20 pt
    line = ppr_attr("w:spacing", "w:line")
    line_rule = ppr_attr("w:spacing", "w:lineRule")
    if line and line_rule:
        try:
            if line_rule == "auto":
                tokens.append(f"line-height:{int(line) / 240.0:.2f}")
            else:
                tokens.append(f"line-height:{int(line) / 20.0:.1f}pt")
        except (TypeError, ValueError):
            logger.debug("行距值解析失败(跳过该段行距回填): line=%s, lineRule=%s", line, line_rule)
    # 段前段后(w:spacing before/after,单位 1/20 pt)
    for tag, prop in (("w:before", "margin-top"), ("w:after", "margin-bottom")):
        v = ppr_attr("w:spacing", tag)
        if v:
            try:
                pt = int(v) / 20.0
            except (TypeError, ValueError):
                pt = 0.0
            if pt:
                tokens.append(f"{prop}:{pt:.1f}pt")
    # 字体/字号(取首段 run 的直接格式)
    east_asia: str | None = None
    sz: int | None = None
    for r in pa.runs:
        r_pr = r._element.find(qn("w:rPr"))
        if r_pr is None:
            continue
        r_fonts = r_pr.find(qn("w:rFonts"))
        if r_fonts is not None and east_asia is None:
            east_asia = r_fonts.get(qn("w:eastAsia"))
        s = r_pr.find(qn("w:sz"))
        if s is not None and sz is None:
            try:
                sz = int(s.get(qn("w:val")))
            except (TypeError, ValueError):
                sz = None
    if east_asia:
        tokens.append(f"font-family:{east_asia}")
    if sz:
        tokens.append(f"font-size:{sz / 2:.0f}pt")
    return ";".join(tokens)


def recover_paragraph_typography(html: str, docx_path: str) -> str:
    """按源 docx 段排版回填 mammoth HTML 的 <p>/<hN> 内联 style。失败不阻断,原样返回。

    Args:
        html: mammoth.convert_to_html 产物。
        docx_path: 与 mammoth 同源的 .docx 文件路径(python-docx 只读 .docx)。
    """
    if not html or not html.strip():
        return html or ""
    try:
        doc = Document(docx_path)
    except Exception as e:  # noqa: BLE001
        logger.warning("排版回填读取 docx 失败,跳过: %s", e)
        return html
    paras = [p for p in doc.paragraphs if p.text and p.text.strip()]
    if not paras:
        return html
    src_texts = [_normalize(p.text) for p in paras]
    src_styles = [_paragraph_style(p) for p in paras]

    wrapper = lxml_html.fromstring("<div>" + html + "</div>")
    blocks = [e for e in wrapper if e.tag in _BLOCK_TAGS]
    applied = 0
    for elem in blocks:
        t = _normalize("".join(elem.itertext()))
        if not t:
            continue
        try:
            idx = src_texts.index(t)  # 顺序文本精确匹配
        except ValueError:
            continue
        style = src_styles[idx]
        if not style:
            continue
        existing = elem.get("style") or ""
        # 幂等:该段已带排版 style(重复回填会叠加)则跳过
        if any(k in existing for k in ("text-align:", "font-family:", "font-size:",
                                       "text-indent:", "line-height:", "margin-")):
            continue
        elem.set("style", (existing + ";" if existing else "") + style)
        applied += 1
        # 命中后从候选里移除该段,避免同名重复段错配
        del src_texts[idx]
        del src_styles[idx]
    if applied == 0:
        return html
    # method="xml"+encoding="utf-8" 整根序列化:仅无属性的 wrapper 根会被实体转义,
    # 子元素属性(如 font-family:宋体)以原始 UTF-8 输出;再剥掉 wrapper 即得干净 HTML。
    serialized = etree.tostring(wrapper, method="xml", encoding="utf-8").decode("utf-8")
    return serialized[len("<div>"):-len("</div>")]
