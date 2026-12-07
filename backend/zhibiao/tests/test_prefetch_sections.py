from django.test import TestCase

from zhibiao.copilot_tools.tech_tools import build_prefetch_sections
from zhibiao.copilot_writer import _build_user_prompt


class TestBuildPrefetchSections(TestCase):
    def test_empty(self):
        self.assertEqual(build_prefetch_sections(), "")

    def test_bid_analysis_only(self):
        out = build_prefetch_sections(bid_analysis="【技术要求】xxx")
        self.assertIn("招标文件解析（已提供", out)
        self.assertIn("【技术要求】xxx", out)
        self.assertNotIn("已检索资料", out)

    def test_chapter_kb_only(self):
        out = build_prefetch_sections(chapter_kb="【知识库检索结果 1】yyy")
        self.assertIn("已检索资料", out)
        self.assertNotIn("招标文件解析", out)

    def test_both(self):
        out = build_prefetch_sections(bid_analysis="A", chapter_kb="B")
        self.assertIn("招标文件解析", out)
        self.assertIn("已检索资料", out)


class TestUserPromptPrefetch(TestCase):
    def test_injects_bid_analysis(self):
        out = _build_user_prompt(
            catalogue_title="资格要求", template_content=None, chapter_summary="",
            bid_analysis="【资格要求】xxx",
        )
        self.assertIn("招标文件解析（已提供", out)
        self.assertIn("【资格要求】xxx", out)

    def test_injects_chapter_kb(self):
        out = _build_user_prompt(
            catalogue_title="技术方案", template_content=None, chapter_summary="",
            chapter_kb="【知识库检索结果 1】yyy",
        )
        self.assertIn("已检索资料", out)

    def test_no_sections_when_empty(self):
        out = _build_user_prompt(
            catalogue_title="技术方案", template_content=None, chapter_summary="",

        )
        self.assertNotIn("招标文件解析（已提供", out)
        self.assertNotIn("已检索资料", out)
