from django.test import TestCase

from zhibiao.copilot_mermaid_fix import (
    build_mermaid_fix_prompt,
    strip_mermaid_fences,
)


class TestBuildMermaidFixPrompt(TestCase):
    def test_contains_code_and_rules(self):
        out = build_mermaid_fix_prompt("flowchart TD\nA-->B", "syntax error")
        self.assertIn("flowchart TD", out)
        self.assertIn("syntax error", out)
        self.assertIn("中文标签", out)
        self.assertIn("双引号", out)

    def test_no_error_message(self):
        out = build_mermaid_fix_prompt("flowchart TD\nA-->B")
        self.assertNotIn("转换失败的异常信息", out)


class TestStripMermaidFences(TestCase):
    def test_plain_code(self):
        self.assertEqual(strip_mermaid_fences("flowchart TD\nA-->B"), "flowchart TD\nA-->B")

    def test_strip_generic_fence(self):
        out = strip_mermaid_fences("```\nflowchart TD\nA-->B\n```")
        self.assertEqual(out, "flowchart TD\nA-->B")

    def test_strip_mermaid_fence(self):
        out = strip_mermaid_fences("```mermaid\nflowchart TD\nA-->B\n```")
        self.assertEqual(out, "flowchart TD\nA-->B")

    def test_whitespace_stripped(self):
        self.assertEqual(strip_mermaid_fences("  flowchart TD\n  "), "flowchart TD")
