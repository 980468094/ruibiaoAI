"""提取链路 HTML 分节测试:按 h1~h6 切分 mammoth HTML,保留每节 HTML 与纯文本。"""
from django.test import SimpleTestCase

from credit_library.services.section_splitter import split_sections_html


class SplitSectionsHtmlTest(SimpleTestCase):
    def test_basic_split(self):
        html = "<h1>投标函</h1><p>致：【招标人名称】</p><h1>授权委托书</h1><p>本授权书宣告</p>"
        sections = split_sections_html(html)
        self.assertEqual(len(sections), 2)
        self.assertEqual(sections[0]["title"], "投标函")
        self.assertIn("投标函", sections[0]["html"])
        self.assertIn("授权委托书", sections[1]["title"])

    def test_nested_headings_become_flat_sections(self):
        """h1/h2 混合层级按文档顺序平铺成节。"""
        html = "<h1>第一章 资格文件</h1><h2>营业执照</h2><p>统一社会信用代码</p><h2>资质证书</h2><p>等级一级</p>"
        sections = split_sections_html(html)
        titles = [s["title"] for s in sections]
        self.assertEqual(titles, ["第一章 资格文件", "营业执照", "资质证书"])

    def test_section_keeps_table_and_img(self):
        """节内 HTML 保留表格与图片(base64)。"""
        html = (
            '<h1>开标一览表</h1>'
            '<table><tr><td>名称</td><td>金额</td></tr></table>'
            '<img src="data:image/png;base64,iVBORw0KGgo=" />'
        )
        sections = split_sections_html(html)
        self.assertEqual(len(sections), 1)
        self.assertIn("<table>", sections[0]["html"])
        self.assertIn("<img", sections[0]["html"])

    def test_text_field_is_plain_text(self):
        """每节带纯文本 text(供分类/命名用),无 HTML 标签。"""
        html = "<h1>投标函</h1><p><strong>郑重承诺</strong>内容</p>"
        sections = split_sections_html(html)
        self.assertNotIn("<", sections[0]["text"])
        self.assertIn("郑重承诺", sections[0]["text"])

    def test_leading_content_before_first_heading(self):
        """首个标题前的散段归入无标题节。"""
        html = "<p>前言说明</p><h1>投标函</h1><p>正文</p>"
        sections = split_sections_html(html)
        self.assertEqual(sections[0]["title"], "")
        self.assertIn("前言说明", sections[0]["html"])

    def test_empty_html(self):
        self.assertEqual(split_sections_html(""), [])
        self.assertEqual(split_sections_html(None), [])

    def test_no_headings_single_section(self):
        """无标题 HTML 整体作为单节。"""
        html = "<p>只有正文没有标题</p>"
        sections = split_sections_html(html)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["title"], "")
