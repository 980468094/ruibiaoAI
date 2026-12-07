"""订单服务：创建订单、支付成功入账、查单对账、关单与退款。"""
import logging
import random
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from billing.models import BillingProduct, PaymentOrder, QuotaGrant
from billing.services import BillingError
from billing.services import alipay_service, quota_service

logger = logging.getLogger(__name__)


def _cfg_int(name, default):
    try:
        return int(getattr(settings, name, default))
    except (TypeError, ValueError):
        return default


def order_expire_minutes():
    return _cfg_int("BILLING_ORDER_EXPIRE_MINUTES", 30)


def generate_order_no():
    """商户订单号：14 位时间 + 6 位随机，长度 20。"""
    return timezone.now().strftime("%Y%m%d%H%M%S") + f"{random.randint(0, 999999):06d}"


def _parse_amount(value):
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise BillingError("支付金额格式不正确")


def create_order(user, product_code, quantity=1, idempotency_key=None):
    """服务端定价并预下单，返回订单。前端提交的价格/次数/有效期一律忽略。"""
    product = BillingProduct.objects.filter(code=product_code, is_active=True).first()
    if product is None:
        raise BillingError("商品不存在或已下架")

    try:
        quantity = int(quantity or 1)
    except (TypeError, ValueError):
        raise BillingError("购买数量不正确")

    if product.product_type == BillingProduct.TYPE_MAIN:
        if quantity != 1:
            raise BillingError("主套餐每次限购 1 件")
    else:
        if quantity < 1:
            raise BillingError("购买数量不正确")
        max_quantity = _cfg_int("BILLING_ADDON_MAX_QUANTITY", 10)
        if quantity > max_quantity:
            raise BillingError(f"加油包单次最多购买 {max_quantity} 件")
        if not quota_service.has_active_main_plan(user):
            raise BillingError("加油包需在会员有效期内购买")

    if idempotency_key:
        existing = PaymentOrder.objects.filter(
            user=user, idempotency_key=idempotency_key
        ).first()
        if existing is not None:
            return existing

    total_amount = (product.price * quantity).quantize(Decimal("0.01"))
    expire_minutes = order_expire_minutes()
    order = PaymentOrder(
        order_no=generate_order_no(),
        user=user,
        product=product,
        product_code=product.code,
        product_name=product.name,
        product_type=product.product_type,
        unit_price=product.price,
        quota_per_unit=product.quota,
        valid_days=product.valid_days,
        quantity=quantity,
        total_amount=total_amount,
        channel=PaymentOrder.CHANNEL_ALIPAY,
        status=PaymentOrder.STATUS_PENDING,
        idempotency_key=idempotency_key or None,
        expire_time=timezone.now() + timedelta(minutes=expire_minutes),
    )
    try:
        order.save()
    except IntegrityError:
        existing = PaymentOrder.objects.filter(
            user=user, idempotency_key=idempotency_key
        ).first()
        if existing is not None:
            return existing
        raise

    try:
        order.qr_code = alipay_service.precreate(
            order.order_no,
            total_amount,
            f"{product.name} x{quantity}",
            expire_minutes=expire_minutes,
        )
        order.save(update_fields=["qr_code", "update_datetime"])
    except Exception as exc:  # noqa: BLE001
        logger.error("创建支付宝预下单失败 order=%s error=%s", order.order_no, exc)
        # 网关抖动（沙箱 302、超时）不代表这笔单真的失败，保持待支付交给
        # 查单与超时关单任务收尾，避免用户实际付成功却被本地判死
        order.description = f"预下单失败: {exc}"
        order.save(update_fields=["description", "update_datetime"])
        raise BillingError("支付宝下单失败，请稍后重试")

    return order


def _grant_for_paid_order(order):
    """支付成功后按商品类型发放额度；订单号作为幂等键。"""
    if order.product_type == BillingProduct.TYPE_ADDON:
        expire_time = quota_service.member_expire_time(order.user)
        if expire_time is None:
            # 会员在支付期间过期：兜底给一个短有效期，避免发放永不过期额度
            expire_time = timezone.now() + timedelta(
                days=_cfg_int("BILLING_ADDON_FALLBACK_DAYS", 30)
            )
        source = QuotaGrant.SOURCE_ADDON
        valid_days = None
    else:
        expire_time = None
        source = QuotaGrant.SOURCE_MAIN
        valid_days = order.valid_days or None

    grant, created = quota_service.grant_quota(
        order.user,
        source=source,
        quota=order.quota_per_unit * order.quantity,
        valid_days=valid_days,
        expire_time=expire_time,
        order=order,
        remark=f"支付成功发放：{order.product_name} x{order.quantity}",
    )
    return grant, created


def handle_payment_success(order_no, trade_no, total_amount, paid_time=None):
    """订单置为已支付并发放额度，返回 (order, changed)。回调与主动查单共用。"""
    amount = _parse_amount(total_amount)
    with transaction.atomic():
        order = (
            PaymentOrder.objects.select_for_update()
            .filter(order_no=order_no)
            .first()
        )
        if order is None:
            raise BillingError("订单不存在")
        if order.status == PaymentOrder.STATUS_PAID:
            return order, False
        if order.status == PaymentOrder.STATUS_REFUNDED:
            logger.warning("已退款订单收到支付成功通知，忽略 order=%s", order_no)
            return order, False
        if amount != order.total_amount:
            raise BillingError("支付金额与订单金额不一致")

        order.status = PaymentOrder.STATUS_PAID
        order.trade_no = trade_no or order.trade_no
        order.paid_time = paid_time or timezone.now()
        order.save(
            update_fields=["status", "trade_no", "paid_time", "update_datetime"]
        )
        _grant_for_paid_order(order)
        logger.info(
            "订单支付成功 order=%s trade_no=%s amount=%s", order.order_no, order.trade_no, amount
        )
        return order, True


def close_order(order_no, reason="订单超时关闭"):
    """关闭待支付订单。"""
    with transaction.atomic():
        order = (
            PaymentOrder.objects.select_for_update()
            .filter(order_no=order_no)
            .first()
        )
        if order is None or order.status != PaymentOrder.STATUS_PENDING:
            return order, False
        order.status = PaymentOrder.STATUS_CLOSED
        order.closed_time = timezone.now()
        order.description = reason
        order.save(update_fields=["status", "closed_time", "description", "update_datetime"])
        return order, True


def settle_or_close_expired(order):
    """超时订单收尾：先查支付宝，已付款则入账，确认无交易才关闭。

    异步通知可能因公网不可达、验签失败等原因丢失，只靠本地超时判定会
    把已付款的单关掉，而查单任务只扫 pending，关掉后再也不会补账。
    网关本身故障（超时、重定向）时保持待支付，交给下一轮重试。
    """
    try:
        sync_order_from_alipay(order)
    except alipay_service.AlipayError as exc:
        if getattr(exc, "sub_code", "") != alipay_service.TRADE_NOT_EXIST_CODE:
            logger.warning(
                "超时关单前查单未完成，保持待支付 order=%s error=%s", order.order_no, exc
            )
            return False
    order.refresh_from_db()
    if order.status != PaymentOrder.STATUS_PENDING:
        return False
    _, changed = close_order(order.order_no, reason="订单超时关闭")
    return changed


def sync_order_from_alipay(order):
    """主动查单并同步状态，返回是否发生变化。"""
    node = alipay_service.query(order.order_no)
    trade_status = node.get("trade_status")
    if trade_status in alipay_service.TRADE_SUCCESS_STATUSES:
        _, changed = handle_payment_success(
            order.order_no,
            node.get("trade_no"),
            node.get("total_amount") or order.total_amount,
        )
        return changed
    if trade_status == "TRADE_CLOSED" and order.status == PaymentOrder.STATUS_PENDING:
        _, changed = close_order(order.order_no, reason="支付宝交易已关闭")
        return changed
    return False


def refund_order(order, reason="管理员退款"):
    """整单退款：撤销该订单未消费的额度。已消费部分不做回滚。"""
    if order.status != PaymentOrder.STATUS_PAID:
        raise BillingError("仅已支付订单可退款")
    if quota_service.has_consumed_order(order):
        raise BillingError("该订单额度已被使用，不能直接退款，请通过管理员补发处理")

    alipay_service.refund(order.order_no, order.total_amount)
    with transaction.atomic():
        locked = (
            PaymentOrder.objects.select_for_update()
            .filter(id=order.id)
            .first()
        )
        if locked.status == PaymentOrder.STATUS_REFUNDED:
            return locked
        locked.status = PaymentOrder.STATUS_REFUNDED
        locked.refund_time = timezone.now()
        locked.description = reason
        locked.save(
            update_fields=["status", "refund_time", "description", "update_datetime"]
        )
        for grant in locked.quota_grants.filter(is_expired=False):
            quota_service.revoke_grant(grant, remark=reason)
        return locked


def _fmt_dt(value):
    """接口统一返回可读时间字符串，避免前端处理 ISO 格式与时区偏移。"""
    if not value:
        return None
    try:
        return value.strftime("%Y-%m-%d %H:%M:%S")
    except AttributeError:
        return value


def order_payload(order, now=None):
    """订单对外结构，含服务端计算的剩余支付时间。"""
    now = now or timezone.now()
    remaining = 0
    if order.status == PaymentOrder.STATUS_PENDING and order.expire_time:
        remaining = max(int((order.expire_time - now).total_seconds()), 0)
    return {
        "order_no": order.order_no,
        "status": order.status,
        "status_display": order.get_status_display(),
        "product_code": order.product_code,
        "product_name": order.product_name,
        "product_type": order.product_type,
        "quantity": order.quantity,
        "total_amount": f"{order.total_amount:.2f}",
        "qr_code": order.qr_code,
        "expire_time": _fmt_dt(order.expire_time),
        "remaining_seconds": remaining,
        "paid_time": _fmt_dt(order.paid_time),
        "create_datetime": _fmt_dt(order.create_datetime),
    }


def transaction_payload(item):
    return {
        "id": item.id,
        "transaction_type": item.transaction_type,
        "transaction_type_display": item.get_transaction_type_display(),
        "change_quota": item.change_quota,
        "balance_after": item.balance_after,
        "task_id": item.task_id,
        "biz_no": item.biz_no,
        "remark": item.remark,
        "create_datetime": _fmt_dt(item.create_datetime),
    }
