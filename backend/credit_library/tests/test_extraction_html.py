"""P3: 提取模板链路保真重做测试 — HTML 直出 + node_type 标签。mock LLM。"""
from unittest.mock import patch

from django.test import TestCase

from credit_library.services import template_extraction as te


def _mock_llm_response(content: str):
    """构造 mock LLM 响应对象。"""
    class _Resp:
        def __init__(self, c): self.content = c
    return _Resp(content)


class ExtractTemplateHtmlTest(TestCase):
    def test_extract_returns_html_not_markdown(self):
        """extract_template 产出 HTML 内容(含 <p>/<table>/<h2> 等标签)。"""
        section = {
            "index": 1, "title": "法定代表人身份证明",
            "text": "单位名称：________ 法定代表人：________ 职务：________",
        }
        html_content = "<h2>法定代表人身份证明</h2><p>单位名称：【单位名称】</p><p>法定代表人：【法定代表人】</p>"
        with patch.object(te, "_get_llm") as m:
            m.return_value.invoke.return_value = _mock_llm_response(
                f'{{"name": "法定代表人身份证明", "description": "法人身份", "content": "{html_content}"}}')
            result = te.extract_template(section)
        self.assertEqual(result["content"], html_content)
        self.assertIn("<h2>", result["content"])

    def test_extract_preserves_table_structure(self):
        """提取保留 HTML 表格结构。"""
        section = {"index": 2, "title": "开标一览表", "text": "表格内容"}
        html_content = '<table><tr><td>项目</td><td>内容</td></tr><tr><td>名称</td><td>【项目名称】</td></tr></table>'
        with patch.object(te, "_get_llm") as m:
            m.return_value.invoke.return_value = _mock_llm_response(
                f'{{"name": "开标一览表", "description": "开标", "content": "{html_content}"}}')
            result = te.extract_template(section)
        self.assertIn("<table>", result["content"])
        self.assertIn("<tr>", result["content"])


class ClassifySectionsHtmlTest(TestCase):
    def test_classify_returns_node_type(self):
        """classify_sections 返回结果含 node_type 字段。"""
        sections = [
            {"index": 0, "title": "投标函", "text": "我方愿承包..."},
            {"index": 1, "title": "施工组织设计", "text": "施工方案..."},
        ]
        import json
        resp = json.dumps([
            {"index": 0, "is_template": True, "suggested_name": "投标函", "reason": "通用", "node_type": "business"},
            {"index": 1, "is_template": False, "suggested_name": "", "reason": "技术", "node_type": "technical"},
        ], ensure_ascii=False)
        with patch.object(te, "_get_llm") as m:
            m.return_value.invoke.return_value = _mock_llm_response(resp)
            result = te.classify_sections(sections)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["node_type"], "business")
        self.assertEqual(result[1]["node_type"], "technical")
        self.assertTrue(result[0]["is_template"])
        self.assertFalse(result[1]["is_template"])


class ExtractHtmlSectionFidelityTest(TestCase):
    def test_html_section_uses_generalize_not_rewrite(self):
        """HTML 节提取走 generalize(find/replace),内容结构原样保留。"""
        section = {
            "index": 3,
            "title": "开标一览表",
            "text": "项目名称：某电力公司输电工程 金额：500万元",
            "html": '<h2>开标一览表</h2><table><tr><td>项目名称</td><td>某电力公司输电工程</td></tr>'
                    '<tr><td>投标总价</td><td>500万元</td></tr></table>'
                    '<img src="data:image/png;base64,iVBORw0KGgo=" />',
        }
        with patch.object(te, "_get_llm") as m:
            m.return_value.invoke.return_value = _mock_llm_response(
                '{"name": "开标一览表", "description": "开标报价表"}')
            with patch("credit_library.services.template_fill.generalize_template_with_llm") as g:
                g.return_value = (section["html"], [])
                result = te.extract_template(section)
        # 内容 = 泛化后的原 HTML(结构/表格/图片原样),不是 LLM 重写的
        self.assertEqual(result["content"], section["html"])
        self.assertIn("<table>", result["content"])
        self.assertIn("<img", result["content"])
        self.assertEqual(result["name"], "开标一览表")
        # node_type 由关键词分类器判定(开标一览表 → business)
        self.assertEqual(result["node_type"], "business")

    def test_text_section_still_rewrites(self):
        """纯文本节(无 html 字段)仍走整篇重写路径。"""
        section = {"index": 4, "title": "投标函", "text": "我方愿承包某项目"}
        with patch.object(te, "_get_llm") as m:
            m.return_value.invoke.return_value = _mock_llm_response(
                '{"name": "投标函", "description": "函件", "content": "<p>致：【招标人名称】</p>"}')
            result = te.extract_template(section)
        self.assertEqual(result["content"], "<p>致：【招标人名称】</p>")
