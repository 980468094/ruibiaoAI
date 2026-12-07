from django.contrib import admin

from billing.models import (
    BillingProduct,
    PaymentOrder,
    QuotaGrant,
    QuotaTransaction,
    TaskQuotaConsumption,
)


@admin.register(BillingProduct)
class BillingProductAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "product_type", "price", "quota", "valid_days", "is_active", "sort")
    list_filter = ("product_type", "is_active")
    search_fields = ("code", "name")


@admin.register(PaymentOrder)
class PaymentOrderAdmin(admin.ModelAdmin):
    list_display = ("order_no", "user", "product_name", "total_amount", "status", "paid_time", "create_datetime")
    list_filter = ("status", "product_type", "channel")
    search_fields = ("order_no", "trade_no", "user__username", "user__mobile")
    readonly_fields = ("order_no", "trade_no", "create_datetime", "update_datetime")


@admin.register(QuotaGrant)
class QuotaGrantAdmin(admin.ModelAdmin):
    list_display = ("user", "source", "total_quota", "used_quota", "remaining_quota", "expire_time", "is_expired")
    list_filter = ("source", "is_expired")
    search_fields = ("user__username", "user__mobile", "order__order_no")


@admin.register(QuotaTransaction)
class QuotaTransactionAdmin(admin.ModelAdmin):
    list_display = ("user", "transaction_type", "change_quota", "balance_after", "task_id", "biz_no", "create_datetime")
    list_filter = ("transaction_type",)
    search_fields = ("user__username", "user__mobile", "biz_no")


@admin.register(TaskQuotaConsumption)
class TaskQuotaConsumptionAdmin(admin.ModelAdmin):
    list_display = ("task_id", "user", "quota_used", "task_title", "create_datetime")
    search_fields = ("task_id", "user__username", "user__mobile")
