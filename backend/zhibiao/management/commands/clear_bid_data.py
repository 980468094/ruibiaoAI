"""清空历史标书生成记录(不可逆,请先备份)。
删除全部 TaskBid 及其级联表 + 磁盘导出文件。
用法: python manage.py clear_bid_data --yes
"""
import os
import shutil

from django.core.management.base import BaseCommand
from django.conf import settings

from zhibiao.models import TaskBid


class Command(BaseCommand):
    help = "清空历史标书生成记录(级联删除)"

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="确认执行")
        parser.add_argument("--keep-files", action="store_true", help="保留磁盘导出文件")

    def handle(self, *args, **options):
        if not options["yes"]:
            self.stdout.write(self.style.ERROR(
                "这是不可逆操作! 请先备份数据库。"
                "确认后加 --yes 参数执行,例如:\n"
                "  python manage.py clear_bid_data --yes"
            ))
            return

        # 1. 统计
        task_count = TaskBid.objects.count()
        self.stdout.write(f"即将删除 TaskBid: {task_count} 条(级联删除关联表)")

        # 2. 删除 TaskBid(级联 TaskCatalogueStr/Full, TaskBidAnaly, FileList)
        deleted, details = TaskBid.objects.all().delete()
        self.stdout.write(self.style.SUCCESS(f"已删除 ORM 对象: {deleted} 个"))

        # 3. 磁盘导出文件
        if not options["keep_files"]:
            export_dir = os.path.join(settings.MEDIA_ROOT, "export_bid")
            if os.path.isdir(export_dir):
                file_count = len([f for f in os.listdir(export_dir)
                                  if os.path.isfile(os.path.join(export_dir, f))])
                shutil.rmtree(export_dir)
                self.stdout.write(f"已删除导出目录: {export_dir} ({file_count} 个文件)")
            else:
                self.stdout.write("导出目录不存在,跳过")

        self.stdout.write(self.style.SUCCESS("历史标书数据清理完成"))
