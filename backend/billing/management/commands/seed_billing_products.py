"""初始化计费商品（幂等：按 code 更新价格与次数）。"""
from decimal import Decimal

from django.core.management.base import BaseCommand

from billing.models import BillingProduct


PRODUCTS = [
    # 主套餐：月/季/年
    {"code": "main_month", "name": "月卡", "product_type": BillingProduct.TYPE_MAIN,
     "price": Decimal("69.90"), "quota": 2, "valid_days": 30, "sort": 1},
    {"code": "main_quarter", "name": "季卡", "product_type": BillingProduct.TYPE_MAIN,
     "price": Decimal("199.90"), "quota": 6, "valid_days": 90, "sort": 2},
    {"code": "main_year", "name": "年卡", "product_type": BillingProduct.TYPE_MAIN,
     "price": Decimal("799.90"), "quota": 25, "valid_days": 365, "sort": 3},
    # 加油包：1/3/5 次
    {"code": "addon_1", "name": "加油包 1 次", "product_type": BillingProduct.TYPE_ADDON,
     "price": Decimal("36.90"), "quota": 1, "valid_days": 0, "sort": 11},
    {"code": "addon_3", "name": "加油包 3 次", "product_type": BillingProduct.TYPE_ADDON,
     "price": Decimal("109.90"), "quota": 3, "valid_days": 0, "sort": 12},
    {"code": "addon_5", "name": "加油包 5 次", "product_type": BillingProduct.TYPE_ADDON,
     "price": Decimal("179.90"), "quota": 5, "valid_days": 0, "sort": 13},
]


class Command(BaseCommand):
    help = "初始化/更新计费商品（按商品编码幂等）"

    def handle(self, *args, **options):
        created, updated = 0, 0
        for item in PRODUCTS:
            defaults = {key: value for key, value in item.items() if key != "code"}
            _, is_created = BillingProduct.objects.update_or_create(
                code=item["code"], defaults=defaults
            )
            created += 1 if is_created else 0
            updated += 0 if is_created else 1
        self.stdout.write(
            self.style.SUCCESS(f"计费商品已同步：新增 {created} 个，更新 {updated} 个")
        )
