# zhibiao/tests/test_tech_writer_digest.py
"""技术标 [[Mn]] 占位清单链路（与商务标 credit_digest 同源）：

- _collect_credit_digest_section：材料类节点返回清单段 + digest；纯 technical 不注入
- _run_stream_write：成文后 render_placeholders 确定性回填，done 事件回传 cert_keys
- _build_stream_system_prompt(has_digest)：有清单时证书语法换成占位符
"""
from unittest.mock import patch

from django.test import SimpleTestCase

from zhibiao.copilot_tech_writer import (
    _build_stream_system_prompt,
    _collect_credit_digest_section,
    _image_rules,
)
from zhibiao.copilot_tools.credit_digest import MaterialDigest


_DIGEST = MaterialDigest(
    text="[[M1]] · 营业执照 · 编号91110... · 有效期至2030",
    mapping={"[[M1]]": "http://minio/cert.jpg"},
    keys={"[[M1]]": "qualification:12"},
    names={"[[M1]]": "营业执照"},
)


class ImageRulesTest(SimpleTestCase):
    def test_with_digest_uses_placeholder_syntax(self):
        rules = _image_rules(True)
        self.assertIn("[[Mn]]", rules)
        self.assertIn("严禁写任何 URL", rules)

    def test_without_digest_keeps_url_syntax(self):
        rules = _image_rules(False)
        self.assertIn("图片URL", rules)
        self.assertNotIn("[[Mn]]", rules)


class StreamPromptDigestTest(SimpleTestCase):
    def test_prompt_with_digest(self):
        out = _build_stream_system_prompt("资质证书", 1000, has_digest=True)
        self.assertIn("[[Mn]]", out)
        self.assertIn("[[M3]]", out)  # 编号示例出现在规则里
        self.assertNotIn("从随附材料中的图片链接里选取", out)

    def test_prompt_without_digest_keeps_gallery_placeholder(self):
        out = _build_stream_system_prompt("施工组织设计", 1000)
        self.assertIn("[图：", out)
        self.assertNotIn("[[Mn]]", out)


class CollectDigestSectionTest(SimpleTestCase):
    @patch("zhibiao.copilot_tools.credit_digest.collect_credit_digest")
    def test_material_node_returns_section(self, mock_collect):
        mock_collect.return_value = _DIGEST
        section, digest = _collect_credit_digest_section(7, "qualification", "资质证书")
        self.assertIn("企业资信材料清单", section)
        self.assertIn("[[M1]]", section)
        # 清单里绝不出现 URL（URL 零次经过模型）
        self.assertNotIn("http", section)
        self.assertIs(digest, _DIGEST)

    def test_technical_node_not_injected(self):
        section, digest = _collect_credit_digest_section(7, "technical", "施工组织设计")
        self.assertEqual(section, "")
        self.assertIsNone(digest)

    def test_no_company_not_injected(self):
        section, digest = _collect_credit_digest_section(None, "qualification", "资质")
        self.assertEqual(section, "")
        self.assertIsNone(digest)


class RunStreamWriteRenderTest(SimpleTestCase):
    """_run_stream_write 成文后回填占位符并提回材料 key（stream/资信查询全部 mock）。"""

    @patch("zhibiao.copilot_tech_writer._collect_credit_sections", return_value="")
    @patch("zhibiao.copilot_tech_writer.classify_node_type", return_value="qualification")
    @patch("zhibiao.stream_writer.stream_write_chapter")
    @patch("zhibiao.copilot_tools.credit_digest.collect_credit_digest")
    def test_placeholders_rendered_and_keys_collected(
        self, mock_collect, mock_stream, _mock_classify, _mock_sections
    ):
        mock_collect.return_value = _DIGEST
        mock_stream.return_value = "# 资质\n\n![营业执照]([[M1]])"

        from zhibiao.copilot_tech_writer import _run_stream_write

        content, keys = _run_stream_write(
            catalogue_title="资质证书",
            chapter_context="章节背景",
            company_id=7,
        )
        self.assertIn("http://minio/cert.jpg", content)
        self.assertNotIn("[[M1]]", content)
        self.assertEqual(keys, ["qualification:12"])

    @patch("zhibiao.copilot_tech_writer._collect_credit_sections", return_value="")
    @patch("zhibiao.copilot_tech_writer.classify_node_type", return_value="technical")
    @patch("zhibiao.stream_writer.stream_write_chapter")
    @patch("zhibiao.copilot_tools.credit_digest.collect_credit_digest")
    def test_technical_node_passes_through(
        self, mock_collect, mock_stream, _mock_classify, _mock_sections
    ):
        mock_stream.return_value = "# 方案\n\n[图：施工总平面图]"
        from zhibiao.copilot_tech_writer import _run_stream_write

        content, keys = _run_stream_write(
            catalogue_title="施工组织设计", chapter_context="背景", company_id=7,
        )
        mock_collect.assert_not_called()
        self.assertIn("[图：施工总平面图]", content)
        self.assertEqual(keys, [])
