# backend/credit_library/tests/test_template_fill.py
from unittest.mock import patch, MagicMock

from django.test import TestCase

from credit_library.services.template_fill import (
    apply_text_replacements,
    generalize_template_with_llm,
)


class ApplyTextReplacementsTest(TestCase):
    def test_replaces_text_only(self):
        html = "<p>致:XX公司,兹证明</p>"
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【投标人名称】"}])
        self.assertIn("【投标人名称】", out)
        self.assertNotIn("XX公司", out)

    def test_preserves_tags_and_attrs(self):
        html = '<p class="x"><strong>XX公司</strong>投标</p>'
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【投标人名称】"}])
        self.assertIn('<p class="x">', out)
        self.assertIn("<strong>【投标人名称】</strong>", out)

    def test_replaces_across_split_text_nodes(self):
        # 文本被 strong 拆成两段:"致:" + "XX公司" + "投标" —— find 仍应命中 XX公司 所在节点
        html = "<p>致:<strong>XX公司</strong>投标</p>"
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【投标人名称】"}])
        self.assertIn("【投标人名称】", out)

    def test_find_not_in_content_is_noop(self):
        html = "<p>无占位符的正文</p>"
        out = apply_text_replacements(html, [{"find": "不存在", "replace": "【X】"}])
        self.assertEqual(out, html)

    def test_does_not_touch_attr_values(self):
        # find 出现在属性值里时不应替换(只动文本节点)
        html = '<a href="/XX公司/path">XX公司</a>'
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【X】"}])
        self.assertIn('href="/XX公司/path"', out)  # 属性不变
        self.assertIn(">【X】<", out)              # 文本被替换

    def test_multiple_replacements(self):
        html = "<p>XX公司于2024年投标</p>"
        out = apply_text_replacements(html, [
            {"find": "XX公司", "replace": "【投标人名称】"},
            {"find": "2024年", "replace": "【日期】"},
        ])
        self.assertIn("【投标人名称】", out)
        self.assertIn("【日期】", out)

    def test_empty_replacements_passthrough(self):
        html = "<p>正文</p>"
        self.assertEqual(apply_text_replacements(html, []), html)

    def test_invalid_replacement_entry_skipped(self):
        html = "<p>XX公司</p>"
        # 缺 find / find 非 str —— 跳过,不抛
        out = apply_text_replacements(html, [{"replace": "【X】"}, {"find": 123, "replace": "【X】"}])
        self.assertEqual(out, html)

    def test_legitimately_percent_encoded_url_preserved(self):
        # 已是合法 percent-encode 的 URL 必须原样保留,不得被反向 decode 改写
        html = '<p><a href="https://example.com/wiki/%E4%B8%AD%E5%9B%BD">链接</a></p>'
        out = apply_text_replacements(html, [{"find": "链接", "replace": "点此"}])
        self.assertIn('href="https://example.com/wiki/%E4%B8%AD%E5%9B%BD"', out)
        self.assertIn(">点此<", out)
        # 同时确认原始中文 href 也不被改动
        html2 = '<p><a href="https://example.com/中文路径">链接</a></p>'
        out2 = apply_text_replacements(html2, [{"find": "链接", "replace": "点此"}])
        self.assertIn('href="https://example.com/中文路径"', out2)


class GeneralizeTemplateWithLlmTest(TestCase):
    def test_applies_llm_replacements(self):
        html = "<p>致:XX公司</p>"
        fake_resp = MagicMock()
        fake_resp.content = '[{"find": "XX公司", "replace": "【投标人名称】"}]'
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.return_value = fake_resp
            out, warnings = generalize_template_with_llm(html)
        self.assertIn("【投标人名称】", out)
        self.assertNotIn("XX公司", out)

    def test_find_miss_produces_warning(self):
        html = "<p>无目标词</p>"
        fake_resp = MagicMock()
        fake_resp.content = '[{"find": "不存在", "replace": "【X】"}]'
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.return_value = fake_resp
            out, warnings = generalize_template_with_llm(html)
        self.assertEqual(out, html)
        self.assertTrue(any("不存在" in w for w in warnings))

    def test_llm_error_passthrough(self):
        html = "<p>正文</p>"
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.side_effect = RuntimeError("LLM 挂了")
            out, warnings = generalize_template_with_llm(html)
        self.assertEqual(out, html)
        self.assertTrue(len(warnings) > 0)

    def test_empty_list_passthrough(self):
        html = "<p>已是空白模板</p>"
        fake_resp = MagicMock()
        fake_resp.content = "[]"
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.return_value = fake_resp
            out, warnings = generalize_template_with_llm(html)
        self.assertEqual(out, html)
        self.assertEqual(warnings, [])
