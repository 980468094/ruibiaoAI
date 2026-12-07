"""
catalog_extract 空输入拦截测试

回归点：招标文件解析遗留 result="" 的空行时，catalog_extract 曾拿空提示词
去调 LLM，模型对话式答复（"您提供的内容为空"）击穿 with_structured_output，
最终在目录生成步骤报出难以理解的 "Invalid json output" 错误。
现在空输入必须在前置校验处直接抛业务异常。
"""
from django.test import SimpleTestCase

from zhibiao.Util.agents.extract_catalog import catalog_extract


class TestCatalogExtractEmptyInput(SimpleTestCase):
    def test_empty_string_raises_value_error(self):
        with self.assertRaises(ValueError) as ctx:
            catalog_extract("")
        self.assertIn("目录内容为空", str(ctx.exception))

    def test_whitespace_only_raises_value_error(self):
        with self.assertRaises(ValueError):
            catalog_extract("  \n\t ")

    def test_none_raises_value_error(self):
        with self.assertRaises(ValueError):
            catalog_extract(None)


class TestCatalogExtractDeterministicPath(SimpleTestCase):
    """编号目录走确定性解析，不依赖 LLM"""

    def test_numbered_catalog_extracts_first_level_only(self):
        result = catalog_extract("1 技术方案\n1.1 总体设计\n2 售后服务\n2.1 响应时间")
        self.assertEqual(result, {"outline": [
            {"index": "1", "title": "技术方案"},
            {"index": "2", "title": "售后服务"},
        ]})
