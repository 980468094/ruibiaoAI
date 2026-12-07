"""分批导出大表为 JSON,避免 MySQL 2006 断连。
用法: python manage.py dump_large_table zhibiao.TaskCatalogueFull --batch 200 --out backups/tcf.json
"""
import json
from django.core.management.base import BaseCommand
from django.core import serializers
from django.apps import apps


class Command(BaseCommand):
    help = "分批导出大表 JSON"

    def add_arguments(self, parser):
        parser.add_argument("model", help="app.Model 格式")
        parser.add_argument("--batch", type=int, default=200, help="每批行数")
        parser.add_argument("--out", required=True, help="输出文件路径")

    def handle(self, *args, **options):
        model = apps.get_model(options["model"])
        batch = options["batch"]
        out = options["out"]
        pk_name = model._meta.pk.name
        qs = model.objects.order_by(pk_name)
        last_pk = None
        total = 0
        with open(out, "w", encoding="utf-8") as f:
            f.write("[\n")
            first = True
            while True:
                page = qs.all()
                if last_pk is not None:
                    page = page.filter(**{f"{pk_name}__gt": last_pk})
                page = page[:batch]
                rows = list(page)
                if not rows:
                    break
                last_pk = getattr(rows[-1], pk_name)
                data = json.loads(serializers.serialize("json", rows))
                for item in data:
                    if not first:
                        f.write(",\n")
                    json.dump(item, f, ensure_ascii=False, indent=2)
                    first = False
                    total += 1
                if total % 1000 == 0:
                    self.stdout.write(f"  已导出 {total} 行...")
            f.write("\n]\n")
        self.stdout.write(self.style.SUCCESS(f"导出完成: {total} 行 -> {out}"))
