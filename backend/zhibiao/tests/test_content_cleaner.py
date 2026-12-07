from django.test import SimpleTestCase

from zhibiao.Util.content_cleaner import ChapterContentCollector, sanitize_chapter_content


class ChapterContentCollectorTest(SimpleTestCase):
    def test_drops_narration_before_tool_call(self):
        """工具调用前的叙述消息（"我先查询…"）不进入最终正文"""
        c = ChapterContentCollector()
        c.feed_message("好的，我先查询招标文件对本章节的要求。")
        c.notify_tool_start()
        c.feed_message("(1) 项目概况\n本项目为污水处理厂建设工程。")
        content = c.final_content()
        self.assertNotIn("好的", content)
        self.assertIn("项目概况", content)

    def test_no_tool_call_keeps_everything(self):
        """未调用工具时，全部消息都是正文"""
        c = ChapterContentCollector()
        c.feed_message("(1) 项目概况\n")
        c.feed_message("本项目为污水处理厂建设工程。")
        self.assertEqual(c.final_content(), "(1) 项目概况\n本项目为污水处理厂建设工程。")

    def test_fallback_to_all_when_segment_empty(self):
        """最后一次工具调用之后没有任何文本时，回退到全部积累文本，避免内容丢失"""
        c = ChapterContentCollector()
        c.feed_message("(1) 项目概况\n本项目为污水处理厂建设工程。")
        c.notify_tool_start()  # 时序异常：工具在正文之后才发出
        content = c.final_content()
        self.assertIn("项目概况", content)

    def test_filters_think_blocks(self):
        """<think> 推理过程被过滤（含跨消息拆分）"""
        c = ChapterContentCollector()
        c.feed_message("<think>思考一下")
        c.feed_message("推理过程</think>(1) 正文内容")
        self.assertEqual(c.final_content(), "(1) 正文内容")

    def test_filters_undefined_and_empty(self):
        c = ChapterContentCollector()
        self.assertEqual(c.feed_message(""), "")
        self.assertEqual(c.feed_message("undefined"), "")
        c.feed_message("正文")
        self.assertEqual(c.final_content(), "正文")


class SanitizeChapterContentTest(SimpleTestCase):
    def test_strips_leading_preamble(self):
        text = "以下是「项目概况」章节的正文内容：\n\n(1) 项目概况\n本项目为污水处理厂建设工程。"
        cleaned = sanitize_chapter_content(text)
        self.assertFalse(cleaned.startswith("以下"))
        self.assertIn("项目概况", cleaned)

    def test_strips_leading_narrative_variants(self):
        for preamble in [
            "好的，我将根据招标文件要求编写本章节内容。",
            "根据招标文件的要求，现编制本章节内容如下：",
            "已完成章节编写，内容如下：",
            "下面开始撰写正文。",
        ]:
            text = preamble + "\n(1) 项目概况\n本项目内容。"
            cleaned = sanitize_chapter_content(text)
            self.assertNotIn(preamble, cleaned, msg=preamble)
            self.assertIn("项目概况", cleaned)

    def test_strips_trailing_meta(self):
        text = "(1) 项目概况\n本项目为污水处理厂建设工程。\n\n以上内容为本章节的全部内容，共计约1500字。"
        cleaned = sanitize_chapter_content(text)
        self.assertNotIn("字数", cleaned)
        self.assertNotIn("以上", cleaned)
        self.assertIn("建设工程", cleaned)

    def test_strips_trailing_offer_to_help(self):
        text = "(1) 项目概况\n本项目内容。\n如需进一步调整或补充，请随时告诉我。"
        cleaned = sanitize_chapter_content(text)
        self.assertNotIn("请随时告诉我", cleaned)

    def test_keeps_normal_content_untouched(self):
        """正常正文（含合法开头"已按照…标准"、结尾表格）不被误伤"""
        text = (
            "(1) 质量管理体系\n"
            "已按照ISO9001标准建立质量管理体系，覆盖项目全过程。\n"
            "表：质量控制点\n"
            "| 控制点 | 要求 |\n"
            "|----------|----------|\n"
            "| 进场验收 | 全检 |"
        )
        self.assertEqual(sanitize_chapter_content(text), text)

    def test_never_strips_structural_lines(self):
        """表格行/图片/图表标题/占位符即使在首尾也不剔除"""
        text = "![营业执照](/media/cert.png)\n\n(1) 说明\n内容。"
        cleaned = sanitize_chapter_content(text)
        self.assertIn("![营业执照]", cleaned)

    def test_returns_original_if_everything_would_be_stripped(self):
        """清洗后为空时返回原文，避免误删导致内容丢失"""
        text = "字数统计：共500字。"
        self.assertTrue(sanitize_chapter_content(text))

    def test_empty_input(self):
        self.assertEqual(sanitize_chapter_content(""), "")
        self.assertIsNone(sanitize_chapter_content(None))