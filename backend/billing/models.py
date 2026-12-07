"""订单、商品与额度账务模型。

金额一律使用 Decimal；订单保存商品快照，后续改价不影响历史订单。
余额不单独维护账户表，直接汇总有效 QuotaGrant.remaining_quota，避免双份余额失配。
"""
from decimal import Decimal

from django.conf import settings
from django.db import models

from dvadmin.utils.models import CoreModel, table_prefix


class BillingProduct(CoreModel):
    """可售商品：主套餐 / 加油包。价格、次数、有效期只由服务端决定。"""

    TYPE_MAIN = "main"
    TYPE_ADDON = "addon"
    TYPE_CHOICES = (
        (TYPE_MAIN, "主套餐"),
        (TYPE_ADDON, "加油包"),
    )

    code = models.CharField(max_length=64, unique=True, verbose_name="商品编码")
    name = models.CharField(max_length=128, verbose_name="商品名称")
    product_type = models.CharField(
        max_length=16, choices=TYPE_CHOICES, default=TYPE_MAIN, verbose_name="商品类型"
    )
    price = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00"), verbose_name="单价(元)"
    )
    quota = models.PositiveIntegerField(default=1, verbose_name="包含次数")
    valid_days = models.PositiveIntegerField(
        default=0, verbose_name="有效天数", help_text="0 表示跟随会员到期时间（加油包）"
    )
    sort = models.IntegerField(default=1, verbose_name="排序")
    is_active = models.BooleanField(default=True, verbose_name="是否上架")

    class Meta:
        db_table = table_prefix + "billing_product"
        verbose_name = "计费商品"
        verbose_name_plural = verbose_name
        ordering = ("sort", "id")

    def __str__(self):
        return f"{self.name}({self.code})"


class PaymentOrder(CoreModel):
    """支付订单。订单号即业务幂等键，支付宝回调与主动查单都以此为准。"""

    STATUS_PENDING = "pending"
    STATUS_PAID = "paid"
    STATUS_CLOSED = "closed"
    STATUS_REFUNDED = "refunded"
    STATUS_CHOICES = (
        (STATUS_PENDING, "待支付"),
        (STATUS_PAID, "已支付"),
        (STATUS_CLOSED, "已关闭"),
        (STATUS_REFUNDED, "已退款"),
    )

    CHANNEL_ALIPAY = "alipay"
    CHANNEL_CHOICES = ((CHANNEL_ALIPAY, "支付宝"),)

    order_no = models.CharField(max_length=32, unique=True, db_index=True, verbose_name="商户订单号")
    user = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_constraint=False,
        related_name="payment_orders",
        verbose_name="下单用户",
    )
    product = models.ForeignKey(
        to=BillingProduct,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="orders",
        verbose_name="商品",
    )
    # 商品快照：改价/下架不影响已下单记录
    product_code = models.CharField(max_length=64, verbose_name="商品编码快照")
    product_name = models.CharField(max_length=128, verbose_name="商品名称快照")
    product_type = models.CharField(max_length=16, verbose_name="商品类型快照")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="单价快照")
    quota_per_unit = models.PositiveIntegerField(default=1, verbose_name="单件次数快照")
    valid_days = models.PositiveIntegerField(default=0, verbose_name="有效天数快照")
    quantity = models.PositiveIntegerField(default=1, verbose_name="购买数量")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="应付总额")

    channel = models.CharField(
        max_length=16, choices=CHANNEL_CHOICES, default=CHANNEL_ALIPAY, verbose_name="支付渠道"
    )
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, verbose_name="订单状态", db_index=True
    )
    trade_no = models.CharField(
        max_length=64, null=True, blank=True, db_index=True, verbose_name="支付宝交易号"
    )
    qr_code = models.TextField(null=True, blank=True, verbose_name="支付二维码内容")
    idempotency_key = models.CharField(max_length=64, null=True, blank=True, verbose_name="前端幂等键")

    expire_time = models.DateTimeField(verbose_name="支付过期时间")
    paid_time = models.DateTimeField(null=True, blank=True, verbose_name="支付时间")
    closed_time = models.DateTimeField(null=True, blank=True, verbose_name="关闭时间")
    refund_time = models.DateTimeField(null=True, blank=True, verbose_name="退款时间")

    class Meta:
        db_table = table_prefix + "billing_payment_order"
        verbose_name = "支付订单"
        verbose_name_plural = verbose_name
        ordering = ("-create_datetime",)
        indexes = [
            models.Index(fields=["user", "status"], name="billing_order_user_status_idx"),
        ]
        # MySQL 唯一索引允许多个 NULL，未传幂等键的订单不受影响
        unique_together = (("user", "idempotency_key"),)

    def __str__(self):
        return f"{self.order_no}({self.status})"


class QuotaGrant(CoreModel):
    """一批额度的发放记录（订单/新客/存量/管理员补发）。"""

    SOURCE_NEW_USER = "new_user"
    SOURCE_EXISTING = "existing_user"
    SOURCE_MAIN = "main_plan"
    SOURCE_ADDON = "addon"
    SOURCE_ADMIN = "admin_grant"
    SOURCE_CHOICES = (
        (SOURCE_NEW_USER, "新客赠送"),
        (SOURCE_EXISTING, "存量用户赠送"),
        (SOURCE_MAIN, "主套餐"),
        (SOURCE_ADDON, "加油包"),
        (SOURCE_ADMIN, "管理员补发"),
    )

    user = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_constraint=False,
        related_name="quota_grants",
        verbose_name="用户",
    )
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES, verbose_name="额度来源")
    order = models.ForeignKey(
        to=PaymentOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="quota_grants",
        verbose_name="关联订单",
    )
    # 幂等键：同一个新客/同一笔订单只会发放一次
    dedup_key = models.CharField(
        max_length=96, unique=True, null=True, blank=True, verbose_name="发放幂等键"
    )
    total_quota = models.PositiveIntegerField(default=0, verbose_name="总次数")
    used_quota = models.PositiveIntegerField(default=0, verbose_name="已用次数")
    remaining_quota = models.PositiveIntegerField(default=0, verbose_name="剩余次数")
    start_time = models.DateTimeField(verbose_name="生效时间")
    expire_time = models.DateTimeField(null=True, blank=True, verbose_name="过期时间")
    is_expired = models.BooleanField(default=False, verbose_name="是否已过期", db_index=True)

    class Meta:
        db_table = table_prefix + "billing_quota_grant"
        verbose_name = "额度批次"
        verbose_name_plural = verbose_name
        ordering = ("expire_time", "id")
        indexes = [
            models.Index(fields=["user", "is_expired"], name="billing_grant_user_exp_idx"),
        ]

    def __str__(self):
        return f"{self.user_id}:{self.source}:{self.remaining_quota}/{self.total_quota}"


class QuotaTransaction(CoreModel):
    """不可变额度流水：发放、消费、过期、撤销、退款、管理员调整。"""

    TYPE_GRANT = "grant"
    TYPE_CONSUME = "consume"
    TYPE_EXPIRE = "expire"
    TYPE_REVOKE = "revoke"
    TYPE_REFUND = "refund"
    TYPE_ADJUST = "adjust"
    TYPE_CHOICES = (
        (TYPE_GRANT, "发放"),
        (TYPE_CONSUME, "消费"),
        (TYPE_EXPIRE, "过期"),
        (TYPE_REVOKE, "撤销"),
        (TYPE_REFUND, "退款"),
        (TYPE_ADJUST, "管理员调整"),
    )

    user = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_constraint=False,
        related_name="quota_transactions",
        verbose_name="用户",
    )
    grant = models.ForeignKey(
        to=QuotaGrant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="transactions",
        verbose_name="额度批次",
    )
    order = models.ForeignKey(
        to=PaymentOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="transactions",
        verbose_name="关联订单",
    )
    transaction_type = models.CharField(max_length=16, choices=TYPE_CHOICES, verbose_name="流水类型")
    change_quota = models.IntegerField(default=0, verbose_name="额度变化", help_text="发放为正，消费/过期为负")
    balance_after = models.IntegerField(default=0, verbose_name="变化后该批次剩余")
    task_id = models.BigIntegerField(null=True, blank=True, db_index=True, verbose_name="关联标书任务")
    biz_no = models.CharField(max_length=64, null=True, blank=True, verbose_name="业务单号")
    remark = models.CharField(max_length=255, null=True, blank=True, verbose_name="备注")

    class Meta:
        db_table = table_prefix + "billing_quota_transaction"
        verbose_name = "额度流水"
        verbose_name_plural = verbose_name
        ordering = ("-create_datetime",)
        indexes = [
            models.Index(fields=["user", "transaction_type"], name="billing_tx_user_type_idx"),
        ]

    def __str__(self):
        return f"{self.user_id}:{self.transaction_type}:{self.change_quota}"


class TaskQuotaConsumption(CoreModel):
    """任务级扣次记录：task_id 唯一，保证每本标书终身只扣一次。"""

    task_id = models.BigIntegerField(unique=True, db_index=True, verbose_name="标书任务ID")
    user = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_constraint=False,
        related_name="task_quota_consumptions",
        verbose_name="用户",
    )
    grant = models.ForeignKey(
        to=QuotaGrant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="task_consumptions",
        verbose_name="所用额度批次",
    )
    transaction = models.ForeignKey(
        to=QuotaTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="task_consumptions",
        verbose_name="消费流水",
    )
    quota_used = models.PositiveIntegerField(default=1, verbose_name="消耗次数")
    task_title = models.CharField(max_length=255, null=True, blank=True, verbose_name="任务标题快照")

    class Meta:
        db_table = table_prefix + "billing_task_consumption"
        verbose_name = "任务扣次记录"
        verbose_name_plural = verbose_name
        ordering = ("-create_datetime",)

    def __str__(self):
        return f"task={self.task_id} user={self.user_id}"
