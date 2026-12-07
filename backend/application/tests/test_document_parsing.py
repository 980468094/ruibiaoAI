"""document_parsing 单元测试：docx→md 转换质量与分发逻辑。

.doc→docx 依赖本机 LibreOffice，属集成测试范畴，此处不覆盖
（smoke 验证见 docs 与手工流程）。
"""
import os
import shutil
import tempfile
import unittest.mock

from django.test import SimpleTestCase

from application.util.document_parsing import (
    docx_to_markdown,
    ensure_docx,
    html_to_markdown,
)


def _build_sample_docx(path: str) -> str:
    """用 python-docx 生成含标题/正文/下划线/表格的样例 docx。"""
    from docx import Document

    doc = Document()
    doc.add_heading("投标人须知", level=1)
    doc.add_heading("项目概况", level=2)
    doc.add_paragraph("本项目为某园区建设工程。")
    p = doc.add_paragraph()
    p.add_run("重要提示").underline = True
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "条款"
    table.cell(0, 1).text = "内容"
    table.cell(1, 0).text = "工期"
    table.cell(1, 1).text = "90日历天"
    doc.save(path)
    return path


class DocxToMarkdownTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmp = tempfile.mkdtemp(prefix="doc2md_test_")
        cls.docx_path = _build_sample_docx(os.path.join(cls._tmp, "sample.docx"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.md = docx_to_markdown(self.docx_path)

    def test_headings_preserved_as_atx(self):
        self.assertIn("# 投标人须知", self.md)
        self.assertIn("## 项目概况", self.md)

    def test_body_text_preserved(self):
        self.assertIn("本项目为某园区建设工程。", self.md)

    def test_table_content_preserved(self):
        self.assertIn("90日历天", self.md)
        self.assertIn("工期", self.md)

    def test_no_embedded_images_noise(self):
        # 图片应被剥离，不得出现 base64 data URI
        self.assertNotIn("<img", self.md)
        self.assertNotIn("data:image", self.md)

    def test_unsupported_ext_raises(self):
        with self.assertRaises(ValueError):
            docx_to_markdown("whatever.pdf")

    def test_ensure_docx_passthrough(self):
        self.assertEqual(ensure_docx(self.docx_path), self.docx_path)

    def test_ensure_docx_unsupported_ext_raises(self):
        with self.assertRaises(ValueError):
            ensure_docx("whatever.xlsx")


class HtmlToMarkdownFallbackTests(SimpleTestCase):
    def test_falls_back_to_markify_without_pandoc(self):
        html = "<h1>标题一</h1><p>段落内容</p>"
        with unittest.mock.patch("pypandoc.convert_text", side_effect=OSError("pandoc not found")):
            md = html_to_markdown(html)
        self.assertIn("# 标题一", md)
        self.assertIn("段落内容", md)

    def test_pandoc_converts_headings(self):
        md = html_to_markdown("<h1>标题一</h1><p>段落内容</p>")
        self.assertIn("标题一", md)
        self.assertIn("段落内容", md)
