"""列表项（项目符号 / 自动编号）缩进测试。

背景：pandoc 把列表缩进写在 numbering.xml 的 lvl 上
（bullet：``left=720 hanging=360``；decimal：``left=720 hanging=360``），
符号后的分隔符是 tab（``w:suff`` 未写 = 默认 tab）。
段落自身不带 ``w:ind`` 时显示正常：符号落在 360twips(0.63cm)，
tab 跳到 720twips(1.27cm)，间隙约一个悬挂区宽度。

一旦导出美化阶段把段落直接格式写成 ``left=0 / firstLine=0``，
悬挂缩进被清零，符号后的 tab 失去对齐目标，只能跳到「默认制表位」
（pandoc 参考文档 ``settings.xml`` 里 ``defaultTabStop=720twips≈1.27cm``），
于是项目符号和正文之间空出一大段——也就是"间隙比较大"。

修复：列表项显式给出悬挂缩进（符号起点 = left - hanging，正文起点 = left）。
"""
import os
import tempfile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from django.test import SimpleTestCase

from zhibiao.Util.export_styles import (
    LIST_HANGING_PT,
    LIST_LEFT_INDENT_PT,
    apply_paragraph_style,
    ensure_list_hanging_indent,
)

# pandoc / 参考文档 settings.xml 的默认制表位（twips）——符号后的 tab 若失去
# 悬挂缩进对齐目标，就会跳到这个位置，产生肉眼可见的大间隙。
DEFAULT_TAB_STOP_TWIPS = 720
# 一个项目符号（Symbol 字体 U+F0B7，12pt）的宽度上限，悬挂区必须能容下它
SYMBOL_WIDTH_TWIPS = 240


def _ind(para):
    """段落直接格式里的 w:ind 属性（键去命名空间）。"""
    pPr = para._element.pPr
    if pPr is None:
        return {}
    ind = pPr.find(qn('w:ind'))
    if ind is None:
        return {}
    return {k.split('}')[-1]: v for k, v in ind.attrib.items()}


def _mark_numbered(para, ilvl='0', num_id='1'):
    """给段落打上 w:numPr，模拟 pandoc 生成的列表项。"""
    pPr = para._element.get_or_add_pPr()
    numPr = OxmlElement('w:numPr')
    ilvl_el = OxmlElement('w:ilvl')
    ilvl_el.set(qn('w:val'), ilvl)
    num_id_el = OxmlElement('w:numId')
    num_id_el.set(qn('w:val'), num_id)
    numPr.append(ilvl_el)
    numPr.append(num_id_el)
    # w:pPr 子元素顺序敏感：numPr 排在 widowControl 之后、suppressLineNumbers 之前
    pPr.insert_element_before(
        numPr, 'w:suppressLineNumbers', 'w:pBdr', 'w:shd', 'w:tabs',
        'w:suppressAutoHyphens', 'w:kinsoku', 'w:wordWrap', 'w:overflowPunct',
        'w:topLinePunct', 'w:autoSpaceDE', 'w:autoSpaceDN', 'w:bidi',
        'w:adjustRightInd', 'w:snapToGrid', 'w:spacing', 'w:ind',
        'w:contextualSpacing', 'w:mirrorIndents', 'w:suppressOverlap', 'w:jc',
        'w:textDirection', 'w:textAlignment', 'w:textboxTightWrap',
        'w:outlineLvl', 'w:divId', 'w:cnfStyle', 'w:rPr', 'w:sectPr',
        'w:pPrChange',
    )
    return para


# 导出配置里正文样式的形状：列表项由 beautify 阶段补上 left_indent=0
LIST_STYLE_CFG = {'font_size': 12, 'left_indent': 0, 'first_line_indent': 0,
                  'line_spacing': 18, 'alignment': 'left'}
BODY_STYLE_CFG = {'font_size': 12, 'first_line_indent': 2, 'line_spacing': 18,
                  'alignment': 'left'}


class ListItemIndentTest(SimpleTestCase):
    """apply_paragraph_style 对列表项的缩进处理。"""

    def test_list_item_gets_hanging_indent(self):
        doc = Document()
        para = doc.add_paragraph('GB/T 1094.1-2013《电力变压器 第1部分：总则》')
        apply_paragraph_style(para, dict(LIST_STYLE_CFG))
        ind = _ind(para)
        self.assertEqual(ind.get('left'), str(int(LIST_LEFT_INDENT_PT * 20)))
        self.assertEqual(ind.get('hanging'), str(int(LIST_HANGING_PT * 20)))

    def test_list_item_has_no_first_line_indent(self):
        """列表项不能带 firstLine，否则悬挂缩进失效。"""
        doc = Document()
        para = doc.add_paragraph('DL/T 572-2021《电力变压器运行规程》')
        apply_paragraph_style(para, dict(LIST_STYLE_CFG))
        self.assertNotIn('firstLine', _ind(para))

    def test_body_paragraph_keeps_first_line_indent(self):
        """普通正文不能被误伤：首行缩进 2 字符，且无悬挂。"""
        doc = Document()
        para = doc.add_paragraph('本文针对电力变压器检修提出方案。')
        apply_paragraph_style(para, dict(BODY_STYLE_CFG))
        ind = _ind(para)
        self.assertEqual(ind.get('firstLine'), '480')
        self.assertNotIn('hanging', ind)

    def test_hanging_is_wider_than_symbol(self):
        self.assertGreaterEqual(LIST_HANGING_PT * 20, SYMBOL_WIDTH_TWIPS)

    def test_hanging_never_exceeds_left_indent(self):
        """悬挂不能大于左缩进，否则符号会被推到页面左边距之外。"""
        self.assertLessEqual(LIST_HANGING_PT, LIST_LEFT_INDENT_PT)

    def test_symbol_tab_lands_before_default_tab_stop(self):
        """符号 + 悬挂区必须短于默认制表位，tab 才会停在正文起点。

        若悬挂区宽度超过默认制表位，编号后的 tab 会跳过正文起点、
        落到下一个默认制表位上——就是间隙过大的那一步。
        """
        self.assertLess(LIST_HANGING_PT * 20, DEFAULT_TAB_STOP_TWIPS)


class EnsureListHangingIndentTest(SimpleTestCase):
    """ensure_list_hanging_indent 兜底。"""

    def test_fixes_numbered_paragraph(self):
        doc = Document()
        para = _mark_numbered(doc.add_paragraph('GB 20052-2020《电力变压器能效限定值及能效等级》'))
        fixed = ensure_list_hanging_indent(doc)
        self.assertEqual(fixed, 1)
        ind = _ind(para)
        self.assertEqual(ind.get('left'), str(int(LIST_LEFT_INDENT_PT * 20)))
        self.assertEqual(ind.get('hanging'), str(int(LIST_HANGING_PT * 20)))

    def test_skips_plain_paragraph(self):
        doc = Document()
        para = doc.add_paragraph('普通正文段落。')
        self.assertEqual(ensure_list_hanging_indent(doc), 0)
        self.assertEqual(_ind(para), {})

    def test_repairs_zeroed_indent(self):
        """已被写成 left=0/firstLine=0 的列表段落必须被改为悬挂缩进。"""
        doc = Document()
        para = _mark_numbered(doc.add_paragraph('IEC 60076系列标准（对应国家标准的技术参照）'))
        pf = para.paragraph_format
        pf.left_indent = Pt(0)
        pf.first_line_indent = Pt(0)
        ensure_list_hanging_indent(doc)
        self.assertNotIn('firstLine', _ind(para))
        self.assertEqual(_ind(para).get('hanging'), str(int(LIST_HANGING_PT * 20)))

    def test_idempotent(self):
        doc = Document()
        _mark_numbered(doc.add_paragraph('第一项'))
        ensure_list_hanging_indent(doc)
        self.assertEqual(ensure_list_hanging_indent(doc), 0)

    def test_multi_level_lists_all_handled(self):
        doc = Document()
        for ilvl in ('0', '1', '2'):
            _mark_numbered(doc.add_paragraph(f'第{ilvl}层'), ilvl=ilvl)
        self.assertEqual(ensure_list_hanging_indent(doc), 3)

    def test_survives_roundtrip(self):
        """存盘读回后悬挂缩进仍在（验证直接格式确实写进了 XML）。"""
        doc = Document()
        para = _mark_numbered(doc.add_paragraph('GB/T 6451-2023《油浸式电力变压器技术参数和要求》'))
        ensure_list_hanging_indent(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'list.docx')
            doc.save(path)
            reloaded = Document(path)
            target = reloaded.paragraphs[0]
            ind = _ind(target)
            self.assertEqual(ind.get('hanging'), str(int(LIST_HANGING_PT * 20)))
            self.assertEqual(ind.get('left'), str(int(LIST_LEFT_INDENT_PT * 20)))

    def test_left_indent_matches_two_chars_of_12pt(self):
        """列表正文起点约等于正文首行缩进 2 字符（24pt），视觉才连贯。"""
        self.assertLessEqual(abs(LIST_LEFT_INDENT_PT - 24.0), 6.0)


class TwipsUnitTest(SimpleTestCase):
    def test_pt_to_twips_factor(self):
        """1pt = 20 twips，避免常量单位写错。"""
        self.assertEqual(Pt(1).twips, 20)
