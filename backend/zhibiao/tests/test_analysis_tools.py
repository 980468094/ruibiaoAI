"""
analysis_tools 单元测试

测试 query_bid_analysis 工具与 query_analysis_text 可复用查询函数（按需查询 TaskBidAnaly 解析结果）。

用 TransactionTestCase 而非 TestCase：工具/函数内部为生产环境的 sync_to_async 线程场景调用
close_old_connections()，而 TestCase 的 atomic 块会关闭 autocommit，导致 close_old_connections()
在事务中关掉连接（Django 判定 autocommit 与 AUTOCOMMIT 不一致即关闭），后续查询报 2006/
TransactionManagementError。TransactionTestCase 不包 atomic 块，autocommit 保持开启，可正常验证。
"""
from django.test import TransactionTestCase

from zhibiao.copilot_tools.analysis_tools import _do_query, create_analysis_tool
from zhibiao.copilot_tools.analysis_tools import query_analysis_text
from zhibiao.models import TaskBid, TaskBidAnaly


class TestQueryBidAnalysis(TransactionTestCase):
    def setUp(self):
        self.task = TaskBid.objects.create(bid_name="测试标书")
        TaskBidAnaly.objects.create(
            task=self.task,
            analy_name="基本信息解析",
            result="项目名称：某园区工程\n工期：180天",
        )
        TaskBidAnaly.objects.create(
            task=self.task,
            analy_name="资格要求",
            result="须具备施工总承包一级资质",
        )

    def test_filter_by_name(self):
        result = _do_query(self.task.id, ["基本信息解析"])
        self.assertEqual(result.result_type, "success")
        self.assertIn("基本信息解析", result.text_result_for_llm)
        self.assertIn("某园区工程", result.text_result_for_llm)
        self.assertNotIn("施工总承包", result.text_result_for_llm)

    def test_all_when_names_empty(self):
        result = _do_query(self.task.id, [])
        self.assertEqual(result.result_type, "success")
        self.assertIn("基本信息解析", result.text_result_for_llm)
        self.assertIn("资格要求", result.text_result_for_llm)

    def test_no_match(self):
        result = _do_query(self.task.id, ["不存在的解析项"])
        self.assertEqual(result.result_type, "success")
        self.assertIn("未找到", result.text_result_for_llm)

    def test_tool_created(self):
        tool = create_analysis_tool(self.task.id)
        self.assertEqual(tool.name, "query_bid_analysis")
        self.assertTrue(tool.description)
        self.assertIsNotNone(tool.handler)


class TestQueryAnalysisText(TransactionTestCase):
    def setUp(self):
        self.task = TaskBid.objects.create(bid_name="测试标书")
        TaskBidAnaly.objects.create(task=self.task, analy_name="基本信息解析", result="项目名称：某园区工程\n工期：180天")
        TaskBidAnaly.objects.create(task=self.task, analy_name="资格要求", result="须具备施工总承包一级资质")

    def test_filter_by_name(self):
        text = query_analysis_text(self.task.id, ["基本信息解析"])
        self.assertIn("基本信息解析", text)
        self.assertIn("某园区工程", text)
        self.assertNotIn("施工总承包", text)

    def test_all_when_names_empty(self):
        text = query_analysis_text(self.task.id)
        self.assertIn("基本信息解析", text)
        self.assertIn("资格要求", text)

    def test_empty_when_no_rows(self):
        other = TaskBid.objects.create(bid_name="另一个标书")
        self.assertEqual(query_analysis_text(other.id, ["资格要求"]), "")

    def test_truncates_long_item(self):
        TaskBidAnaly.objects.create(task=self.task, analy_name="技术要求", result="长" * 7000)
        text = query_analysis_text(self.task.id, ["技术要求"])
        self.assertIn("内容过长已截断", text)
