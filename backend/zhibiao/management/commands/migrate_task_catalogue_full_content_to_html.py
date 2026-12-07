# backend/zhibiao/management/commands/migrate_task_catalogue_full_content_to_html.py
"""一次性迁移:把 TaskCatalogueFull.content 存量 markdown 转为 HTML。

幂等:已是 HTML(looks_html=True)的行跳过。
用法:python manage.py migrate_task_catalogue_full_content_to_html
"""
import logging

from django.core.management.base import BaseCommand

from credit_library.services.docx_to_html import looks_like_html, markdown_to_html
from zhibiao.models import TaskCatalogueFull

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "把 TaskCatalogueFull content 存量 markdown 迁移为 HTML(幂等)"

    def handle(self, *args, **options):
        total = 0
        converted = 0
        skipped = 0
        failed = 0
        for row in TaskCatalogueFull.objects.all():
            total += 1
            content = row.content or ""
            if not content.strip():
                skipped += 1
                continue
            if looks_like_html(content):
                skipped += 1
                continue
            try:
                row.content = markdown_to_html(content)
                row.save(update_fields=["content"])
                converted += 1
            except Exception as e:
                failed += 1
                logger.error("章节 %s 迁移失败: %s", row.id, e)
        self.stdout.write(self.style.SUCCESS(
            f"迁移完成: 共 {total} 条,转换 {converted},跳过 {skipped},失败 {failed}"))
