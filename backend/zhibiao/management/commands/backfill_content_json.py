"""
存量 HTML 内容 → ProseMirror JSON 回填命令。

用法：
    python manage.py backfill_content_json --batch-size 100
    python manage.py backfill_content_json --task-id 123  # 仅回填指定任务
    python manage.py backfill_content_json --dry-run       # 仅统计，不写入
"""

from django.core.management.base import BaseCommand
from django.db.models import Q
from zhibiao.models import TaskCatalogueFull
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = '将存量 HTML 内容回填为 ProseMirror JSON'

    def add_arguments(self, parser):
        parser.add_argument('--batch-size', type=int, default=100, help='每批处理数量')
        parser.add_argument('--task-id', type=int, default=None, help='仅回填指定任务 ID')
        parser.add_argument('--dry-run', action='store_true', help='仅统计，不写入')

    def handle(self, *args, **options):
        batch_size = options['batch_size']
        task_id = options['task_id']
        dry_run = options['dry_run']

        # 查询条件：有 HTML 内容但无 JSON 内容
        qs = TaskCatalogueFull.objects.filter(
            ~Q(content='') & Q(content__isnull=True) | Q(content__isnull=False),
            content_json__isnull=True,
        ).exclude(content='').exclude(content__isnull=True)

        if task_id:
            qs = qs.filter(task_id=task_id)

        total = qs.count()
        self.stdout.write(f'需要回填的章节数: {total}')

        if dry_run:
            self.stdout.write(self.style.WARNING('dry-run 模式，不写入'))
            return

        if total == 0:
            self.stdout.write(self.style.SUCCESS('无需回填'))
            return

        from zhibiao.Util.html_to_prosemirror import html_to_prosemirror_json

        success = 0
        failed = 0
        processed = 0

        for obj in qs.iterator(chunk_size=batch_size):
            try:
                if obj.content and not obj.content_json:
                    json_data = html_to_prosemirror_json(obj.content)
                    if json_data:
                        obj.content_json = json_data
                        obj.content_format = 'json'
                        obj.save(update_fields=['content_json', 'content_format'])
                        success += 1
                    else:
                        failed += 1
            except Exception as e:
                logger.error(f'转换 ID={obj.id} 失败: {e}')
                failed += 1

            processed += 1
            if processed % batch_size == 0:
                self.stdout.write(f'  已处理 {processed}/{total} (成功 {success}, 失败 {failed})')

        self.stdout.write(self.style.SUCCESS(
            f'回填完成: 总计 {total}, 成功 {success}, 失败 {failed}'
        ))
