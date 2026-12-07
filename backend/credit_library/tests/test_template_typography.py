# backend/credit_library/tests/test_template_typography.py
import os
import tempfile

from django.test import TestCase
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import html as lxml_html

from credit_library.services.docx_to_html import convert_docx_to_html
from credit_library.services.template_typography import recover_paragraph_typography


def _set_east_asia(run, name: str) -> None:
    """给 run 设置 w:rFonts eastAsia 字体(宋体等 CJK 字体走 eastAsia)。"""
    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = r_pr.makeelement(qn("w:rFonts"), {})
        r_pr.append(r_fonts)
    r_fonts.set(qn("w:eastAsia"), name)


def _make_docx(path: str) -> None:
    doc = Document()
    doc.add_heading("法定代表人身份证明", level=1)
    # 居中 + 宋体 + 12pt 的段落(与用户真实文档排版一致)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("（法定代表人委托代理人适用）")
    _set_east_asia(r, "宋体")
    r.font.size = Pt(12)
    # 左对齐 + 楷体 + 14pt
    p2 = doc.add_paragraph()
    r2 = p2.add_run("兹证明【招标人名称】为我单位法定代表人。")
    _set_east_asia(r2, "楷体")
    r2.font.size = Pt(14)
    # 首行缩进 24pt + 1.5 倍行距
    p3 = doc.add_paragraph()
    p3.paragraph_format.first_line_indent = Pt(24)
    p3.paragraph_format.line_spacing = 1.5
    p3.add_run("招标人收到本授权书后视为认可我方委派。")
    doc.save(path)


class RecoverParagraphTypographyTest(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.docx_path = os.path.join(self.tmp, "sample.docx")
        _make_docx(self.docx_path)

    def _recovered(self) -> str:
        html = convert_docx_to_html(self.docx_path)
        return recover_paragraph_typography(html, self.docx_path)

    def _blocks_with_text(self, html: str):
        doc = lxml_html.fromstring("<div>" + html + "</div>")
        out = []
        for e in doc:
            txt = (e.text_content() or "").strip()
            out.append((e.tag, txt, e.get("style")))
        return out

    def test_centered_songti_12pt_recovered(self):
        blocks = self._blocks_with_text(self._recovered())
        target = next((s for t, x, s in blocks if "（法定代表人委托代理人适用）" in x), None)
        self.assertIsNotNone(target)
        self.assertIn("text-align:center", target)
        self.assertIn("font-family:宋体", target)
        self.assertIn("font-size:12pt", target)

    def test_indent_and_line_height_recovered(self):
        blocks = self._blocks_with_text(self._recovered())
        target = next((s for t, x, s in blocks if "收到本授权书" in x), None)
        self.assertIsNotNone(target)
        self.assertIn("text-indent:24pt", target)
        self.assertIn("line-height:1.50", target)

    def test_left_kaiti_14pt_recovered(self):
        blocks = self._blocks_with_text(self._recovered())
        target = next((s for t, x, s in blocks if "兹证明" in x), None)
        self.assertIsNotNone(target)
        self.assertIn("font-family:楷体", target)
        self.assertIn("font-size:14pt", target)
        # 无显式对齐不该被强行注入 left
        self.assertNotIn("text-align", target)

    def test_unstyled_paragraph_untouched(self):
        # 纯文本无排版(mammoth 直接给的简单 html)也能安全往返
        html = "<p>无排版段落</p>"
        out = recover_paragraph_typography(html, self.docx_path)
        # 源 docx 里没有"无排版段落",不会误配
        self.assertIn("<p>无排版段落</p>", out)

    def test_missing_file_returns_original(self):
        html = "<p>正文</p>"
        out = recover_paragraph_typography(html, os.path.join(self.tmp, "nope.docx"))
        self.assertEqual(out, html)

    def test_empty_html(self):
        self.assertEqual(recover_paragraph_typography("", self.docx_path), "")
