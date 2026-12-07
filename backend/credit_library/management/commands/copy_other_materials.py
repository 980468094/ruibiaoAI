"""把一个资信库的 OtherMaterial（证明材料类）补录到另一个资信库。

背景（任务 169）：商务标章节「1.2 110kV变压器型式试验报告及短路电流承受试验
报告」绑定的资信库是 7（示例变压器），而**该库 OtherMaterial 为 0 条**——
所需的「型式试验报告」「型式试验合格证书」等材料全在库 1（示例电气，
两个库挂着同一个统一社会信用代码 91320000XXXXXXXXXX）。

缺料的直接后果是：本章清单里永远匹配不到型式试验报告，模型转而抓了清单里
第一个占位符（营业执照）兜底，正文于是贴满了营业执照。

本命令只补「材料行」，**不复制文件**：新行复用源行的 file_list_id，
指向同一个 FileList / MinIO 对象，因此不产生存储重复。

默认 **只打印不写库**；确认无误后加 --execute 才真正落库。
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from credit_library.models import CreditLibrary, OtherMaterial

# 默认只搬「报告/检测/试验」这一类（型式试验报告、型式试验合格证书、检测报告…）。
# 用 --all 可搬整个 OtherMaterial 类目。
_REPORT_KEYWORDS = ("试验", "检测", "型式", "检验")


class Command(BaseCommand):
    help = "把一个资信库的 OtherMaterial 复制到另一个资信库（默认 dry-run）"

    def add_arguments(self, parser):
        parser.add_argument("--from-library", type=int, default=1,
                            help="源资信库 id（默认 1=示例电气）")
        parser.add_argument("--to-library", type=int, default=7,
                            help="目标资信库 id（默认 7=示例变压器）")
        parser.add_argument("--all", action="store_true",
                            help="搬运全部 OtherMaterial（默认只搬试验/检测类）")
        parser.add_argument("--execute", action="store_true",
                            help="真正写库；不加时只打印将要执行的操作")

    def handle(self, *args, **opts):
        src_id = opts["from_library"]
        dst_id = opts["to_library"]
        try:
            src = CreditLibrary.objects.get(id=src_id)
            dst = CreditLibrary.objects.get(id=dst_id)
        except CreditLibrary.DoesNotExist as exc:
            raise CommandError(f"资信库不存在: {exc}")

        rows = list(OtherMaterial.objects.filter(library_id=src_id).order_by("id"))
        if not opts["all"]:
            rows = [r for r in rows
                    if any(k in (r.title or "") for k in _REPORT_KEYWORDS)]

        # 幂等：目标库已有的同名材料不再重复搬（本命令可能被重复执行）
        existing = set(
            OtherMaterial.objects.filter(library_id=dst_id)
            .values_list("title", flat=True))
        planned = [r for r in rows if r.title not in existing]
        skipped = [r for r in rows if r.title in existing]

        self.stdout.write(
            f"源库 {src_id}（{src.name}） → 目标库 {dst_id}（{dst.name}）")
        self.stdout.write(
            f"待复制 {len(planned)} 条；目标库已有同名、跳过 {len(skipped)} 条\n")
        for row in planned:
            self.stdout.write(
                f"  + [{row.id}] {row.title}  (file_list_id={row.file_list_id})")
        for row in skipped:
            self.stdout.write(f"  = [{row.id}] {row.title}  （目标库已有，跳过）")

        if not opts["execute"]:
            self.stdout.write(self.style.WARNING(
                "\n[dry-run] 未写库。确认无误后加 --execute 执行。"))
            return

        created = 0
        with transaction.atomic():
            for row in planned:
                row.pk = None          # 置空主键 → save 走 INSERT，生成新行
                row.library_id = dst_id
                row.save(force_insert=True)
                created += 1
        self.stdout.write(self.style.SUCCESS(
            f"\n已写入 {created} 条到资信库 {dst_id}（{dst.name}）。"))
