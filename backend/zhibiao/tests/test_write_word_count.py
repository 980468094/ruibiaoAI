"""SSE 帧里的 have_words 必须走统一口径（spec §4.2 / AC4）。"""
from django.test import SimpleTestCase

from zhibiao.services.word_budget import count_words


class TestHaveWordsUsesUnifiedRule(SimpleTestCase):
    def test_markdown_frame_counts_by_rule_not_by_len(self):
        markdown_piece = "## 技术方案\n\n**重点**内容，包含标点。"
        # 汉字：技术方案重点内容包含标点 = 12；中文标点：，。 = 2
        self.assertEqual(count_words(markdown_piece), 14)
        # 与旧口径（原始字符串长度）必须不同，否则说明还没换
        self.assertNotEqual(count_words(markdown_piece), len(markdown_piece))

    def test_html_frame_counts_by_rule_not_by_len(self):
        html_frame = "<p>技术方案</p><table><tr><td>参数</td></tr></table>"
        # 汉字：技术方案参数 = 6
        self.assertEqual(count_words(html_frame), 6)
        self.assertNotEqual(count_words(html_frame), len(html_frame))
