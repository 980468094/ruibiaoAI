"""存量普通用户上线赠送额度（幂等，可重复执行）。"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from billing.models import QuotaGrant
from billing.services import quota_service


class Command(BaseCommand):
    help = "给存量普通用户各发放一次上线赠送额度（按用户幂等）"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只统计不写库")
        parser.add_argument("--user-type", type=int, default=1, help="目标用户类型，默认 1 前台用户")

    def handle(self, *args, **options):
        quota = int(getattr(settings, "BILLING_EXISTING_QUOTA", 1))
        valid_days = int(getattr(settings, "BILLING_EXISTING_VALID_DAYS", 30))
        users = get_user_model().objects.filter(
            is_active=True, is_superuser=False, user_type=options["user_type"]
        )

        total = users.count()
        granted = 0
        skipped = 0
        for user in users.iterator():
            if options["dry_run"]:
                granted += 1
                continue
            _, created = quota_service.grant_quota(
                user,
                source=QuotaGrant.SOURCE_EXISTING,
                quota=quota,
                valid_days=valid_days,
                remark="上线存量用户赠送",
            )
            granted += 1 if created else 0
            skipped += 0 if created else 1

        mode = "（dry-run 未写库）" if options["dry_run"] else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"存量用户 {total} 人，发放 {granted} 人，已发过跳过 {skipped} 人{mode}"
            )
        )
