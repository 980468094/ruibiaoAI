from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from zhibiao.models import TaskBid, TaskCatalogueFull


class MigrateTaskCatalogueFullContentToHtmlTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.task = TaskBid.objects.create(bid_name="测试标书")

    def _make(self, content, title="章节"):
        return TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title=title, level=1, sort_order=0,
            content=content,
        )

    def test_markdown_converted_to_html(self):
        node = self._make("# 标题\n\n正文")
        out = StringIO()
        call_command("migrate_task_catalogue_full_content_to_html", stdout=out)
        node.refresh_from_db()
        self.assertIn("<h1", node.content)

    def test_already_html_row_untouched(self):
        html = "<h1>标题</h1><p>正文</p>"
        node = self._make(html)
        call_command("migrate_task_catalogue_full_content_to_html")
        node.refresh_from_db()
        self.assertEqual(node.content, html)

    def test_second_run_is_idempotent(self):
        node = self._make("# 标题")
        call_command("migrate_task_catalogue_full_content_to_html")
        node.refresh_from_db()
        first = node.content
        self.assertIn("<h1", first)
        # 第二次运行不应再转换(已是 HTML,跳过)
        out = StringIO()
        call_command("migrate_task_catalogue_full_content_to_html", stdout=out)
        node.refresh_from_db()
        self.assertEqual(node.content, first)
        self.assertIn("跳过", out.getvalue())
