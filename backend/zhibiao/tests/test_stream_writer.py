"""两阶段写作·阶段2 流式写作器测试"""
from unittest.mock import patch

from django.test import SimpleTestCase

from zhibiao.stream_writer import StreamWriteError, stream_write_chapter


def _fake_stream(chunks):
    return lambda messages, timeout=None: iter(chunks)


class TestStreamWriteChapter(SimpleTestCase):
    @patch("zhibiao.stream_writer.local_llm_stream")
    def test_streams_deltas_and_returns_full(self, mock_stream):
        mock_stream.side_effect = _fake_stream(["(1) 项目", "概述\n", "内容。"])
        chunks = []
        content = stream_write_chapter("sys", "user", on_chunk=chunks.append)
        # delta 原样逐个回调（真流式上屏）
        self.assertEqual(chunks, ["(1) 项目", "概述\n", "内容。"])
        self.assertEqual(content, "(1) 项目概述\n内容。")
        # system/user 消息结构正确
        messages = mock_stream.call_args[0][0]
        self.assertEqual(messages[0], {"role": "system", "content": "sys"})
        self.assertEqual(messages[1], {"role": "user", "content": "user"})

    @patch("zhibiao.stream_writer.local_llm_stream")
    def test_sanitize_strips_leading_meta(self, mock_stream):
        """首尾元话语清洗作为兜底仍生效。"""
        mock_stream.side_effect = _fake_stream(["好的，以下是本章节正文：\n", "(1) 实质内容"])
        content = stream_write_chapter("sys", "user")
        self.assertEqual(content, "(1) 实质内容")

    @patch("zhibiao.stream_writer.local_llm_stream")
    def test_empty_chunks_skipped(self, mock_stream):
        mock_stream.side_effect = _fake_stream(["", "正文", None])
        chunks = []
        content = stream_write_chapter("sys", "user", on_chunk=chunks.append)
        self.assertEqual(chunks, ["正文"])
        self.assertEqual(content, "正文")

    @patch("zhibiao.stream_writer.local_llm_stream")
    def test_api_error_chunk_raises(self, mock_stream):
        """local_llm_stream 异常时把错误文本当 chunk yield，必须识别为失败而非正文。"""
        mock_stream.side_effect = _fake_stream(["API调用出错: connection refused"])
        with self.assertRaises(StreamWriteError):
            stream_write_chapter("sys", "user")

    @patch("zhibiao.stream_writer.local_llm_stream")
    def test_reasoning_only_error_chunk_raises(self, mock_stream):
        """模型仅输出思考内容（reasoning_content）→ 错误 chunk 必须抛 StreamWriteError，
        而非被当作空文静默处理/触发无意义重试。"""
        mock_stream.side_effect = _fake_stream(
            ["API调用出错: 模型仅输出思考内容（reasoning_content），未产出正文 "
             "(chunks=5, finish_reason='stop', model='glm-5.3-flash')"])
        with self.assertRaises(StreamWriteError) as ctx:
            stream_write_chapter("sys", "user")
        self.assertIn("模型仅输出思考内容", str(ctx.exception))


class TestStreamPrompts(SimpleTestCase):
    """阶段2 prompt 不得残留工具指引（无工具环境下提到工具会诱发模型编造/抱怨）。"""

    def test_tech_stream_prompt_has_no_tool_references(self):
        from zhibiao.copilot_tech_writer import _build_stream_system_prompt

        out = _build_stream_system_prompt(catalogue_title="技术方案", word_count=1000)
        self.assertIn("技术标撰写专家", out)
        self.assertIn("1000", out)
        for tool_ref in ("query_bid_analysis", "search_knowledge", "query_staff"):
            self.assertNotIn(tool_ref, out)

    def test_business_stream_prompt_has_no_tool_references(self):
        from zhibiao.copilot_writer import _build_stream_system_prompt

        out = _build_stream_system_prompt(
            catalogue_title="资格要求", has_template=True, match_source="bid_template")
        self.assertIn("商务标撰写专家", out)
        self.assertNotIn("query_* 工具", out)

    def test_business_prompt_requires_blank_line_between_clauses(self):
        """回归点（任务 169 node 4824）：提示词原先只说"每个子条款应单独成段"，但 markdown
        里单个换行不分段——模型照做后整章仍被 pandoc 并进一个 <p>，页面塌成一坨。
        必须写明"只有空行才算分段"。"""
        from zhibiao.copilot_writer import _build_stream_system_prompt

        out = _build_stream_system_prompt(
            catalogue_title="诚信承诺书", has_template=True, match_source="bid_template")
        self.assertIn("只有空行才算分段", out)

    def test_business_prompts_have_no_m1_literal(self):
        """回归点（任务 169）：示例里写死 `[[M1]]` 会变成模型的默认兜底编号。

        模型需要插图、清单里却找不到对应材料时，它见过的**唯一具体编号**就是
        示例里的 M1，于是写下 `![110kV变压器型式试验报告]([[M1]])`——M1 是
        营业执照，回填后报告章节里贴满了营业执照。示例一律改用 `[[Mn]]`
        这一非真实编号，并明令"清单里没有就 [待补充]"。
        """
        from zhibiao.copilot_writer import (
            _build_stream_system_prompt, _build_user_prompt)

        title = "1.2 110kV变压器型式试验报告及短路电流承受试验报告"
        sys_out = _build_stream_system_prompt(
            catalogue_title=title, has_template=False, match_source="chapter_summary")
        user_out = _build_user_prompt(
            catalogue_title=title, template_content=None,
            chapter_summary="提供型式试验报告复印件并加盖投标人公章")
        for name, out in (("system", sys_out), ("user", user_out)):
            with self.subTest(prompt=name):
                self.assertNotIn("[[M1]]", out)
                self.assertIn("[[Mn]]", out)

    def test_report_chapter_is_routed_to_cert_branch(self):
        """报告类章节必须走"只放图 / 没有则 [待补充]"分支。

        `_CERT_IMAGE_KEYWORDS` 原先不含「试验报告/检测报告/检验报告」，
        任务 169 的报告章节因此落进普通叙述分支，模型自由发挥时才去抓占位符兜底。
        """
        from zhibiao.copilot_writer import _build_user_prompt

        out = _build_user_prompt(
            catalogue_title="1.2 110kV变压器型式试验报告", template_content=None,
            chapter_summary="提供型式试验报告复印件")
        self.assertIn("证照/证书类", out)
        self.assertIn("[待补充]", out)

