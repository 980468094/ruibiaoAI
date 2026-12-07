"""计费定时任务：主动查单、关闭超时订单、额度过期。"""
import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from billing.models import PaymentOrder
from billing.services import order_service, quota_service

logger = logging.getLogger(__name__)


@shared_task
def billing_sync_pending_orders(hours=48):
    """对近期待支付订单主动查单，补偿回调延迟。"""
    since = timezone.now() - timedelta(hours=int(hours))
    queryset = PaymentOrder.objects.filter(
        status=PaymentOrder.STATUS_PENDING, create_datetime__gte=since
    ).order_by("id")[:200]
    changed = 0
    for order in queryset:
        try:
            if order_service.sync_order_from_alipay(order):
                changed += 1
        except Exception as exc:  # noqa: BLE001 - 单笔失败不影响其它订单
            logger.warning("主动查单失败 order=%s error=%s", order.order_no, exc)
    return changed


@shared_task
def billing_close_expired_orders():
    """关闭已超时的待支付订单，关闭前先确认支付宝侧确实没付款。"""
    expired = PaymentOrder.objects.filter(
        status=PaymentOrder.STATUS_PENDING, expire_time__lt=timezone.now()
    ).order_by("id")[:200]
    closed = 0
    for order in expired:
        try:
            if order_service.settle_or_close_expired(order):
                closed += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("关闭订单失败 order=%s error=%s", order.order_no, exc)
    return closed


@shared_task
def billing_expire_grants():
    """额度批次过期归零并写流水。"""
    return quota_service.expire_grants()
