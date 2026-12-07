"""章节切分单元测试"""
from django.test import SimpleTestCase

from credit_library.services.section_splitter import split_sections


class TestSplitSections(SimpleTestCase):
    def test_markdown_headings(self):
        text = "# 投标函\n\n致：招标人\n\n## 售后服务承诺书\n\n我司承诺..."
        sections = split_sections(text)
        self.assertEqual(len(sections), 2)
        self.assertEqual(sections[0]["title"], "投标函")
        self.assertIn("致：招标人", sections[0]["text"])
        self.assertEqual(sections[1]["title"], "售后服务承诺书")
        self.assertIn("我司承诺", sections[1]["text"])

    def test_heuristic_chapter_headings(self):
        text = "第一章 投标函\n内容一\n第二章 法定代表人授权书\n内容二"
        sections = split_sections(text)
        self.assertEqual(len(sections), 2)
        self.assertEqual(sections[0]["title"], "第一章 投标函")
        self.assertEqual(sections[1]["title"], "第二章 法定代表人授权书")

    def test_numbered_headings(self):
        text = "1 资格审查资料\n1.1 企业营业执照\n2 报价文件\n2.1 投标函"
        sections = split_sections(text)
        self.assertEqual(len(sections), 4)
        self.assertEqual(sections[0]["title"], "1 资格审查资料")

    def test_plain_text_single_section(self):
        text = "这是没有任何标题的纯文本内容，只有一段话。"
        sections = split_sections(text)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["title"], "")

    def test_indices_and_offsets(self):
        text = "# 甲\n乙\n# 丙\n丁"
        sections = split_sections(text)
        self.assertEqual([s["index"] for s in sections], [0, 1])
        self.assertEqual(sections[0]["char_start"], 0)
        self.assertEqual(sections[1]["text"], "# 丙\n丁")
        self.assertEqual(sections[1]["char_end"], len(text))
