"""页眉 / 页脚继承正文首行缩进导致的"前面多一个空格、看着不居中"测试。

背景：`Normal` 样式为了让正文首行缩进 2 字符，带上了 `w:ind @w:firstLine=480`（0.85cm）。
页眉页脚段落用的是 Word 内置 `Header` / `Footer` 样式，二者 `basedOn=Normal`，
于是**静默继承**了这个缩进：段落本身 `jc=center`，但整行被右移 0.85cm——
页眉图片（15cm，版心 15.005cm）甚至会被顶出右边距，视觉上就是"前面多了一个空格、没居中"。
"""
import base64
import os
import tempfile

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from django.test import SimpleTestCase

from zhibiao.Util.word_template import (
    _clear_header_footer_para,
    _zero_para_indent,
    add_page_number_footer,
)

# 正文 Normal 的首行缩进：2 字符 × 12pt = 24pt = 480 twips（与真实导出文档一致）
NORMAL_FIRST_LINE_TWIPS = 480


def _ind(para):
    """返回段落直接格式里的 w:ind 属性字典（键去掉命名空间）。"""
    pPr = para._element.pPr
    if pPr is None:
        return {}
    ind = pPr.find(qn('w:ind'))
    if ind is None:
        return {}
    return {k.split('}')[-1]: v for k, v in ind.attrib.items()}


def _jc(para):
    pPr = para._element.pPr
    if pPr is None:
        return None
    jc = pPr.find(qn('w:jc'))
    return jc.get(qn('w:val')) if jc is not None else None


def _make_doc(sections=1):
    """构造一个 Normal 带首行缩进 2 字符的文档（模拟真实导出文档的样式继承关系）。"""
    doc = Document()
    doc.styles['Normal'].paragraph_format.first_line_indent = Pt(24)
    for _ in range(sections - 1):
        doc.add_section()
    return doc


def _hf_paragraphs(doc):
    """收集所有节的 页眉/首页页眉/页脚/首页页脚 段落。"""
    out = []
    for section in doc.sections:
        for hf in (section.header, section.first_page_header,
                   section.footer, section.first_page_footer):
            out.extend(hf.paragraphs)
    return out


def _all_indented_paragraphs(doc):
    """返回所有 缩进未清零 的页眉页脚段落。"""
    bad = []
    for para in _hf_paragraphs(doc):
        ind = _ind(para)
        # 必须显式写了 firstLine=0，否则 Header/Footer 样式仍会从 Normal 继承 480
        if ind.get('firstLine') != '0':
            bad.append(('firstLine', ind, para.text))
    return bad


def _footer_image_count(hf):
    """页脚里含图片的段落数。"""
    n = 0
    for para in hf.paragraphs:
        el = para._element
        if el.findall('.//' + qn('w:drawing')) or el.findall('.//' + qn('w:pict')):
            n += 1
    return n


class ZeroParaIndentTest(SimpleTestCase):
    """_zero_para_indent：把三向缩进显式写 0。"""

    def test_writes_zero_first_line_indent(self):
        doc = _make_doc()
        para = doc.add_paragraph('测试')
        _zero_para_indent(para)
        ind = _ind(para)
        self.assertEqual(ind.get('firstLine'), '0')

    def test_writes_zero_left_and_right_indent(self):
        doc = _make_doc()
        para = doc.add_paragraph('测试')
        _zero_para_indent(para)
        ind = _ind(para)
        self.assertEqual(ind.get('left'), '0')
        self.assertEqual(ind.get('right'), '0')

    def test_overrides_style_inherited_indent(self):
        """Normal 有 480 首行缩进时，清零后的直接格式必须覆盖样式。"""
        doc = _make_doc()
        normal_ind = doc.styles['Normal'].element.find(qn('w:pPr')).find(qn('w:ind'))
        self.assertEqual(normal_ind.get(qn('w:firstLine')), str(NORMAL_FIRST_LINE_TWIPS))

        para = doc.add_paragraph('测试')
        _zero_para_indent(para)
        self.assertEqual(_ind(para).get('firstLine'), '0')


class ClearHeaderFooterParaTest(SimpleTestCase):
    """_clear_header_footer_para：清内容 + 居中 + 无缩进。"""

    def test_centers_and_zeroes_indent(self):
        doc = _make_doc()
        hf = doc.sections[0].header
        para = _clear_header_footer_para(hf)
        self.assertEqual(_jc(para), 'center')
        self.assertEqual(_ind(para).get('firstLine'), '0')

    def test_clears_existing_runs(self):
        doc = _make_doc()
        hf = doc.sections[0].header
        hf.paragraphs[0].add_run('残留文字')
        para = _clear_header_footer_para(hf)
        self.assertEqual(para.text, '')


class AddPageNumberFooterTest(SimpleTestCase):
    """add_page_number_footer：所有页眉页脚段落都必须首行缩进归零。"""

    def test_no_header_footer_paragraph_inherits_first_line_indent(self):
        doc = _make_doc()
        add_page_number_footer(doc)
        bad = _all_indented_paragraphs(doc)
        self.assertEqual(bad, [], f'以下页眉页脚段落仍继承首行缩进: {bad}')

    def test_every_header_footer_paragraph_is_centered(self):
        doc = _make_doc()
        add_page_number_footer(doc)
        for para in _hf_paragraphs(doc):
            self.assertEqual(_jc(para), 'center',
                             f'页眉页脚段落未居中: {para.text!r}')

    def test_normal_style_keeps_body_first_line_indent(self):
        """正文首行缩进不能被误伤——只清页眉页脚自身。"""
        doc = _make_doc()
        add_page_number_footer(doc)
        normal_ind = doc.styles['Normal'].element.find(qn('w:pPr')).find(qn('w:ind'))
        self.assertEqual(normal_ind.get(qn('w:firstLine')),
                         str(NORMAL_FIRST_LINE_TWIPS))

    def test_multi_section_all_handled(self):
        doc = _make_doc(sections=3)
        add_page_number_footer(doc)
        self.assertEqual(_all_indented_paragraphs(doc), [])

    def test_footer_keeps_page_number_field(self):
        doc = _make_doc()
        add_page_number_footer(doc)
        xml = doc.sections[0].footer.paragraphs[0]._element
        instrs = [t.text for t in xml.iter(qn('w:instrText'))]
        self.assertIn('PAGE', instrs)

    def test_header_picture_is_15cm_and_centered(self):
        doc = _make_doc()
        add_page_number_footer(doc)
        para = doc.sections[0].header.paragraphs[0]
        extents = list(para._element.iter(
            '{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent'))
        self.assertTrue(extents, '页眉图片未写入')
        self.assertAlmostEqual(int(extents[0].get('cx')) / 360000.0, 15.0, places=2)
        self.assertEqual(_jc(para), 'center')
        self.assertEqual(_ind(para).get('firstLine'), '0')

    def test_first_page_header_footer_handled(self):
        doc = _make_doc()
        add_page_number_footer(doc)
        section = doc.sections[0]
        self.assertTrue(section.different_first_page_header_footer)
        for hf in (section.first_page_header, section.first_page_footer):
            for para in hf.paragraphs:
                self.assertEqual(_jc(para), 'center')
                self.assertEqual(_ind(para).get('firstLine'), '0')

    def test_idempotent(self):
        """重复调用不应叠加出多张页脚图，缩进仍为 0。"""
        doc = _make_doc()
        add_page_number_footer(doc)
        add_page_number_footer(doc)
        self.assertEqual(_all_indented_paragraphs(doc), [])
        self.assertEqual(_footer_image_count(doc.sections[0].footer), 1)
        self.assertEqual(_footer_image_count(doc.sections[0].first_page_footer), 1)


class RoundTripTest(SimpleTestCase):
    """真实往返：存盘再读回，缩进仍为 0（验证直接格式确实写进了 XML）。"""

    def test_saved_file_has_zero_indent(self):
        doc = _make_doc(sections=2)
        add_page_number_footer(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'hf.docx')
            doc.save(path)
            reloaded = Document(path)
            self.assertEqual(_all_indented_paragraphs(reloaded), [])
            for para in _hf_paragraphs(reloaded):
                self.assertEqual(_jc(para), 'center')

    def test_header_image_width_survives_roundtrip(self):
        doc = _make_doc()
        add_page_number_footer(doc)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'hf.docx')
            doc.save(path)
            reloaded = Document(path)
            para = reloaded.sections[0].header.paragraphs[0]
            extents = list(para._element.iter(
                '{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent'))
            self.assertTrue(extents)
            self.assertAlmostEqual(int(extents[0].get('cx')) / 360000.0, 15.0, places=2)
