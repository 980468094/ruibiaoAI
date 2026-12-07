"""
doc_tools 单元测试

测试文档查阅工具的四个工具：
- get_document_overview / get_document_headings / search_document / read_document_lines
"""
import asyncio
import os
import tempfile

from django.test import SimpleTestCase

from copilot.tools import ToolInvocation
from zhibiao.copilot_tools.doc_tools import create_doc_tools


SAMPLE_MD = """# 投标人须知

## 1. 项目概况

本项目为某园区建设工程。

## 2. 投标人资格要求

投标人须具备施工总承包资质。

1.1 资格审查资料
企业营业执照副本

1.2 类似业绩
近三年类似工程业绩
"""


async def _invoke(tool, args_dict):
    """直接调用工具 handler（跳过 SDK 会话）"""
    inv = ToolInvocation(
        session_id="test",
        tool_call_id="c1",
        tool_name=tool.name,
        arguments=args_dict,
    )
    return await tool.handler(inv)


class TestDocTools(SimpleTestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".md")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(SAMPLE_MD)
        self.tools = create_doc_tools(self.path)
        self.tool_map = {t.name: t for t in self.tools}

    def tearDown(self):
        os.unlink(self.path)

    def test_tool_names(self):
        self.assertEqual(
            set(self.tool_map.keys()),
            {"get_document_overview", "get_document_headings", "search_document", "read_document_lines"},
        )

    def test_search_document(self):
        result = asyncio.run(_invoke(self.tool_map["search_document"], {"keywords": ["施工总承包"], "max_results": 10}))
        self.assertEqual(result.result_type, "success")
        self.assertIn("投标人须具备施工总承包资质", result.text_result_for_llm)
        self.assertIn("[", result.text_result_for_llm)

    def test_search_not_found(self):
        result = asyncio.run(_invoke(self.tool_map["search_document"], {"keywords": ["不存在的关键词"], "max_results": 10}))
        self.assertEqual(result.result_type, "success")
        self.assertIn("未检索到", result.text_result_for_llm)

    def test_search_multiple_keywords_with_context(self):
        # 一次传多个关键词，返回结果应包含上下文行（前后各 SEARCH_CONTEXT_LINES 行）
        result = asyncio.run(_invoke(self.tool_map["search_document"], {"keywords": ["施工总承包", "项目概况"], "max_results": 10}))
        self.assertEqual(result.result_type, "success")
        self.assertIn("施工总承包", result.text_result_for_llm)
        self.assertIn("项目概况", result.text_result_for_llm)
        # 应包含上下文范围标记
        self.assertIn("第", result.text_result_for_llm)
        self.assertIn("行", result.text_result_for_llm)

    def test_read_document_lines(self):
        result = asyncio.run(_invoke(self.tool_map["read_document_lines"], {"start_line": 1, "end_line": 3}))
        self.assertEqual(result.result_type, "success")
        self.assertIn("投标人须知", result.text_result_for_llm)
        self.assertIn("[1]", result.text_result_for_llm)

    def test_read_out_of_range(self):
        result = asyncio.run(_invoke(self.tool_map["read_document_lines"], {"start_line": 999, "end_line": 1000}))
        self.assertEqual(result.result_type, "failure")

    def test_get_headings(self):
        result = asyncio.run(_invoke(self.tool_map["get_document_headings"], {"limit": 50}))
        self.assertEqual(result.result_type, "success")
        self.assertIn("项目概况", result.text_result_for_llm)
        self.assertIn("投标人资格要求", result.text_result_for_llm)

    def test_get_overview(self):
        result = asyncio.run(_invoke(self.tool_map["get_document_overview"], {}))
        self.assertEqual(result.result_type, "success")
        self.assertIn("行", result.text_result_for_llm)

    def test_missing_file(self):
        tools = create_doc_tools("/nonexistent/path/x.md")
        tool_map = {t.name: t for t in tools}
        result = asyncio.run(_invoke(tool_map["get_document_overview"], {}))
        self.assertEqual(result.result_type, "failure")
