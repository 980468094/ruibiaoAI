# zhibiao/tests/test_idea_text_clean.py
"""目录编写思路文本清洗：流式首部空白过滤 + 落库空行折叠。

背景：模型对部分招标文本会以空行开头（task 209 全部章节均以 "\n\n" 起始），
前端 textarea 原样拼接展示，页面每章顶部总是空几行。
"""
from django.test import SimpleTestCase

from zhibiao.views.write_catalogue_detail import LeadingBlankFilter, _normalize_idea_text


class LeadingBlankFilterTest(SimpleTestCase):
    def test_leading_blank_lines_dropped(self):
        f = LeadingBlankFilter()
        self.assertEqual(f.feed('\n\n'), '')
        self.assertEqual(f.feed('\n8 装配式建筑\n8.1 xxx'), '8 装配式建筑\n8.1 xxx')

    def test_leading_whitespace_across_chunks(self):
        # 开头空行可能分散在多个 chunk 里，逐块过滤
        f = LeadingBlankFilter()
        self.assertEqual(f.feed('\n'), '')
        self.assertEqual(f.feed('\n \n'), '')
        self.assertEqual(f.feed('8 建筑'), '8 建筑')

    def test_first_visible_char_in_same_chunk(self):
        f = LeadingBlankFilter()
        self.assertEqual(f.feed('\n\n8 建筑'), '8 建筑')

    def test_started_passthrough_untouched(self):
        # 起始后的空白（子项间换行等）不属于首部问题，原样透传
        f = LeadingBlankFilter()
        f.feed('8 建筑')
        self.assertEqual(f.feed('\n\n8.1 xxx'), '\n\n8.1 xxx')

    def test_empty_chunk(self):
        f = LeadingBlankFilter()
        self.assertEqual(f.feed(''), '')


class NormalizeIdeaTextTest(SimpleTestCase):
    def test_strip_and_collapse_blank_lines(self):
        text = '\n\n8 标题\n\n\n8.1 xxx [写作要点：y]\n\n8.2 zzz [写作要点：w]\n'
        self.assertEqual(
            _normalize_idea_text(text),
            '8 标题\n8.1 xxx [写作要点：y]\n8.2 zzz [写作要点：w]',
        )

    def test_crlf_normalized(self):
        self.assertEqual(_normalize_idea_text('8 标题\r\n\r\n8.1 x'), '8 标题\n8.1 x')

    def test_clean_text_unchanged(self):
        text = '8 标题\n8.1 xxx [写作要点：y]'
        self.assertEqual(_normalize_idea_text(text), text)

    def test_empty(self):
        self.assertEqual(_normalize_idea_text(''), '')
        self.assertEqual(_normalize_idea_text('\n\n'), '')
