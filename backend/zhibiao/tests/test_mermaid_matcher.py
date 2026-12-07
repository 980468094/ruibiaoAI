# zhibiao/tests/test_mermaid_matcher.py
"""mermaid 匹配器扩展：process_mermaid_charts 同时识别 md fence ```mermaid
与 HTML <pre><code class="language-mermaid"> 两种形式，输出统一为 <img src=".../mermaid/...png">。
测试使用 fixtures + mock subprocess（不依赖 mmdc 二进制）。"""
import os
import re
from unittest.mock import MagicMock, patch

from django.test import TestCase

from zhibiao.views.write_full_content import WriteContent


def _mock_mmdc_success(*args, **kwargs):
    """模拟 mmdc 成功：在 -o 指定路径写一个假 PNG，返回 CompletedProcess-like。"""
    # 解析 -o 参数得到 png_path
    argv = args[0]
    o_idx = argv.index('-o')
    png_path = argv[o_idx + 1]
    with open(png_path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n fake-png-bytes')
    return MagicMock(returncode=0, stdout='', stderr='')


class _BaseMatcherTest(TestCase):
    def setUp(self):
        self.view = WriteContent()
        self.task_id = 999
        self.content_id = 1

    def _img_urls(self, text):
        return re.findall(r'<img src="([^"]+)"', text)


class TestMdFenceMatched(_BaseMatcherTest):
    """(a) md fence ```mermaid 应被匹配并替换为 <img>。"""

    @patch('zhibiao.views.write_full_content.subprocess.run', side_effect=_mock_mmdc_success)
    def test_md_fence_replaced_with_img(self, mock_run):
        content = "```mermaid\nflowchart TD\nA-->B\n```"
        out = self.view.process_mermaid_charts(content, self.task_id, self.content_id)
        self.assertIn('<img src="', out)
        self.assertIn('/media/mermaid/', out)
        self.assertNotIn('```mermaid', out)
        urls = self._img_urls(out)
        self.assertEqual(len(urls), 1)
        self.assertTrue(urls[0].endswith('.png'))


class TestHtmlCodeBlockMatched(_BaseMatcherTest):
    """(b) HTML <pre><code class="language-mermaid"> 应被匹配并替换为 <img>。"""

    @patch('zhibiao.views.write_full_content.subprocess.run', side_effect=_mock_mmdc_success)
    def test_html_code_block_replaced_with_img(self, mock_run):
        content = '<pre><code class="language-mermaid">flowchart TD\nA-->B</code></pre>'
        out = self.view.process_mermaid_charts(content, self.task_id, self.content_id)
        self.assertIn('<img src="', out)
        self.assertIn('/media/mermaid/', out)
        self.assertNotIn('language-mermaid', out)
        urls = self._img_urls(out)
        self.assertEqual(len(urls), 1)
        self.assertTrue(urls[0].endswith('.png'))


class TestNonMermaidNotMatched(_BaseMatcherTest):
    """(c) 非 mermaid 代码块不应被匹配为 mermaid。"""

    @patch('zhibiao.views.write_full_content.subprocess.run', side_effect=_mock_mmdc_success)
    def test_plain_code_block_not_matched(self, mock_run):
        content = '```python\nprint("hello")\n```'
        out = self.view.process_mermaid_charts(content, self.task_id, self.content_id)
        self.assertEqual(out, content)
        mock_run.assert_not_called()

    @patch('zhibiao.views.write_full_content.subprocess.run', side_effect=_mock_mmdc_success)
    def test_html_code_block_other_language_not_matched(self, mock_run):
        content = '<pre><code class="language-python">print("hi")</code></pre>'
        out = self.view.process_mermaid_charts(content, self.task_id, self.content_id)
        self.assertEqual(out, content)
        mock_run.assert_not_called()


class TestMixedContent(_BaseMatcherTest):
    """混合正文：md fence + HTML code-block 同时存在时两者都被匹配。"""

    @patch('zhibiao.views.write_full_content.subprocess.run', side_effect=_mock_mmdc_success)
    def test_both_forms_in_same_content(self, mock_run):
        content = (
            "<p>前言</p>\n"
            "```mermaid\nflowchart TD\nA-->B\n```\n"
            "<p>中间</p>\n"
            '<pre><code class="language-mermaid">sequenceDiagram\nX->>Y</code></pre>\n'
            "<p>结尾</p>"
        )
        out = self.view.process_mermaid_charts(content, self.task_id, self.content_id)
        urls = self._img_urls(out)
        self.assertEqual(len(urls), 2)
        self.assertNotIn('```mermaid', out)
        self.assertNotIn('language-mermaid', out)
        # 正文段落保留
        self.assertIn('<p>前言</p>', out)
        self.assertIn('<p>中间</p>', out)
        self.assertIn('<p>结尾</p>', out)


class TestEmptyAndNone(_BaseMatcherTest):
    def test_none_returns_none(self):
        self.assertIsNone(self.view.process_mermaid_charts(None, self.task_id, self.content_id))

    def test_empty_returns_empty(self):
        self.assertEqual(self.view.process_mermaid_charts('', self.task_id, self.content_id), '')

    def test_no_mermaid_unchanged(self):
        content = "<p>纯正文无图表</p>"
        out = self.view.process_mermaid_charts(content, self.task_id, self.content_id)
        self.assertEqual(out, content)


class TestMermaidImgSizing(_BaseMatcherTest):
    """mermaid 图 <img> 应带 width/height 展示尺寸（封顶 550px），避免 2x 高清图撑满整行。"""

    @staticmethod
    def _make_png_bytes(width, height):
        """用 Pillow 生成一张真实 PNG（让后端能读出尺寸）。"""
        import io

        from PIL import Image as PILImage
        buf = io.BytesIO()
        PILImage.new('RGB', (width, height), 'white').save(buf, format='PNG')
        return buf.getvalue()

    def _run_with_png(self, png_bytes):
        def _mock_mmdc_png(*args, **kwargs):
            argv = args[0]
            png_path = argv[argv.index('-o') + 1]
            with open(png_path, 'wb') as f:
                f.write(png_bytes)
            return MagicMock(returncode=0, stdout='', stderr='')

        with patch('zhibiao.views.write_full_content.subprocess.run', side_effect=_mock_mmdc_png):
            content = "```mermaid\nflowchart TD\nA-->B\n```"
            return self.view.process_mermaid_charts(content, self.task_id, self.content_id)

    def test_oversized_png_capped_at_550(self):
        # 2x 导出的典型宽度：3200px → 展示应封顶 550，高度等比
        out = self._run_with_png(self._make_png_bytes(3200, 1600))
        self.assertRegex(out, r'<img src="[^"]+" width="550" height="275">')

    def test_small_png_keeps_actual_size(self):
        # 未超封顶宽度的小图：直接用 PNG 实际像素，不缩也不放
        out = self._run_with_png(self._make_png_bytes(400, 200))
        self.assertRegex(out, r'<img src="[^"]+" width="400" height="200">')

    def test_corrupt_png_falls_back_to_no_width(self):
        # 假 PNG（Pillow 读不出）→ 退化为不带 width/height，不阻断落库
        out = self._run_with_png(b'\x89PNG\r\n\x1a\n fake-png-bytes')
        self.assertRegex(out, r'<img src="[^"]+">$')


class TestFindMermaidBlocksHelper(TestCase):
    """直接测 _find_mermaid_blocks helper：匹配识别与顺序。"""

    def test_fence_only(self):
        blocks = WriteContent._find_mermaid_blocks("```mermaid\nA-->B\n```")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0][1], "A-->B")

    def test_html_only(self):
        blocks = WriteContent._find_mermaid_blocks(
            '<pre><code class="language-mermaid">A-->B</code></pre>'
        )
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0][1], "A-->B")

    def test_both_in_order(self):
        content = (
            "```mermaid\nFENCE\n```\n"
            '<pre><code class="language-mermaid">HTML</code></pre>'
        )
        blocks = WriteContent._find_mermaid_blocks(content)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0][1], "FENCE")
        self.assertEqual(blocks[1][1], "HTML")

    def test_non_mermaid_not_matched(self):
        blocks = WriteContent._find_mermaid_blocks(
            '```python\nprint(1)\n```<pre><code class="language-js">x</code></pre>'
        )
        self.assertEqual(blocks, [])

    def test_none_returns_empty(self):
        self.assertEqual(WriteContent._find_mermaid_blocks(None), [])

    def test_empty_returns_empty(self):
        self.assertEqual(WriteContent._find_mermaid_blocks(''), [])
