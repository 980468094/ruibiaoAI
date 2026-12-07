from django.test import TestCase

from zhibiao.copilot_rewrite_writer import (
    build_rewrite_system_prompt,
    build_rewrite_user_prompt,
    tool_actions_for,
)


class TestPromptBuilders(TestCase):
    def test_system_prompt(self):
        out = build_rewrite_system_prompt()
        self.assertIn("完整正文", out)
        self.assertIn("HTML 格式", out)
        self.assertNotIn("Markdown", out)

    def test_user_prompt_contains_action_and_content(self):
        out = build_rewrite_user_prompt("polish", "", "原正文")
        self.assertIn("润色", out)
        self.assertIn("原正文", out)

    def test_custom_prompt_substituted(self):
        out = build_rewrite_user_prompt("custom", "增加一段工期说明", "原正文")
        self.assertIn("增加一段工期说明", out)

    def test_tool_actions(self):
        self.assertEqual(tool_actions_for("expand"), ["query_bid_analysis"])
        self.assertEqual(tool_actions_for("rewrite"), ["query_bid_analysis"])
        self.assertEqual(tool_actions_for("polish"), [])
        self.assertEqual(tool_actions_for("shorten"), [])
        self.assertEqual(tool_actions_for("custom"), [])
