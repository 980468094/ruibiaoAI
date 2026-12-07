"""正文写作/改写提示必须给区间，不给 ±50（spec §4.5）。"""
from django.test import SimpleTestCase

from zhibiao.copilot_rewrite_writer import build_rewrite_user_prompt
from zhibiao.copilot_tech_writer import _build_stream_system_prompt


class TestTechStreamPrompt(SimpleTestCase):
    def test_gives_range_not_plus_minus_50(self):
        prompt = _build_stream_system_prompt("施工方案", 1600)
        self.assertIn("1280", prompt)
        self.assertIn("2000", prompt)
        self.assertNotIn("±50", prompt)

    def test_zero_word_count_has_no_word_line(self):
        prompt = _build_stream_system_prompt("施工方案", 0)
        self.assertNotIn("±50", prompt)
        self.assertNotIn("目标字数", prompt)


class TestRewritePrompt(SimpleTestCase):
    def test_gives_range_not_plus_minus_50(self):
        prompt = build_rewrite_user_prompt("expand", "", "<p>x</p>", word_count=1600)
        self.assertIn("1280", prompt)
        self.assertIn("2000", prompt)
        self.assertNotIn("±50", prompt)

    def test_no_word_count_omits_line(self):
        prompt = build_rewrite_user_prompt("polish", "", "<p>x</p>")
        self.assertNotIn("±50", prompt)
        self.assertNotIn("目标字数", prompt)
