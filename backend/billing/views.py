"""计费接口：商品、额度、订单、流水、支付宝回调与管理员操作。"""
import logging

from django.conf import settings
from django.http import HttpResponse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from billing.models import (
    BillingProduct,
    PaymentOrder,
    QuotaGrant,
    QuotaTransaction,
)
from billing.services import BillingError, alipay_service, order_service, quota_service
from dvadmin.system.models import Users
from dvadmin.utils.json_response import DetailResponse, ErrorResponse

logger = logging.getLogger(__name__)


def billing_enabled():
    return bool(getattr(settings, "BILLING_ENABLED", False))


def _error_response(exc: BillingError):
    return ErrorResponse(
        data={"biz_code": exc.code},
        msg=exc.message,
        code=exc.status_code,
        status=exc.status_code,
    )


def _product_payload(product):
    return {
        "code": product.code,
        "name": product.name,
        "product_type": product.product_type,
        "product_type_display": product.get_product_type_display(),
        "price": f"{product.price:.2f}",
        "quota": product.quota,
        "valid_days": product.valid_days,
        "sort": product.sort,
    }


class ProductListView(APIView):
    """当前上架商品。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        products = BillingProduct.objects.filter(is_active=True).order_by("sort", "id")
        return DetailResponse(data=[_product_payload(item) for item in products])


class QuotaView(APIView):
    """当前用户额度摘要。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        summary = quota_service.quota_summary(request.user)
        summary["billing_enabled"] = billing_enabled()
        summary["is_superuser"] = bool(request.user.is_superuser)
        return DetailResponse(data=summary)


class OrderListCreateView(APIView):
    """订单列表与创建订单。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = PaymentOrder.objects.filter(user=request.user).order_by("-create_datetime")
        try:
            page = max(int(request.GET.get("page", 1)), 1)
            limit = min(max(int(request.GET.get("limit", 20)), 1), 100)
        except (TypeError, ValueError):
            page, limit = 1, 20
        total = queryset.count()
        items = queryset[(page - 1) * limit: page * limit]
        return DetailResponse(
            data={
                "results": [order_service.order_payload(item) for item in items],
                "total": total,
                "page": page,
                "limit": limit,
            }
        )

    def post(self, request):
        if not billing_enabled():
            return ErrorResponse(msg="付费功能未开启", code=400, status=400)
        product_code = request.data.get("product_code")
        if not product_code:
            return ErrorResponse(msg="缺少商品编码", code=400, status=400)
        try:
            order = order_service.create_order(
                request.user,
                product_code,
                quantity=request.data.get("quantity", 1),
                idempotency_key=request.data.get("idempotency_key"),
            )
        except BillingError as exc:
            return _error_response(exc)
        return DetailResponse(data=order_service.order_payload(order))


class OrderDetailView(APIView):
    """订单详情：仅本人或超级管理员可查。"""

    permission_classes = [IsAuthenticated]

    def get(self, request, order_no):
        order = PaymentOrder.objects.filter(order_no=order_no).first()
        if order is None:
            return ErrorResponse(msg="订单不存在", code=404, status=404)
        if not request.user.is_superuser and order.user_id != request.user.id:
            return ErrorResponse(msg="无权查看该订单", code=403, status=403)
        return DetailResponse(data=order_service.order_payload(order))


class OrderSyncView(APIView):
    """主动查单：前端轮询期间可调用，用于回调延迟时补状态。"""

    permission_classes = [IsAuthenticated]

    def post(self, request, order_no):
        order = PaymentOrder.objects.filter(order_no=order_no).first()
        if order is None:
            return ErrorResponse(msg="订单不存在", code=404, status=404)
        if not request.user.is_superuser and order.user_id != request.user.id:
            return ErrorResponse(msg="无权查看该订单", code=403, status=403)
        if order.status == PaymentOrder.STATUS_PENDING:
            try:
                order_service.sync_order_from_alipay(order)
            except Exception as exc:  # noqa: BLE001 - 查单失败不影响前端轮询
                logger.warning("订单查单失败 order=%s error=%s", order_no, exc)
            order.refresh_from_db()
        return DetailResponse(data=order_service.order_payload(order))


class TransactionListView(APIView):
    """本人额度流水。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = QuotaTransaction.objects.filter(user=request.user).order_by("-create_datetime")
        try:
            page = max(int(request.GET.get("page", 1)), 1)
            limit = min(max(int(request.GET.get("limit", 20)), 1), 100)
        except (TypeError, ValueError):
            page, limit = 1, 20
        total = queryset.count()
        items = queryset[(page - 1) * limit: page * limit]
        return DetailResponse(
            data={
                "results": [order_service.transaction_payload(item) for item in items],
                "total": total,
                "page": page,
                "limit": limit,
            }
        )


@method_decorator(csrf_exempt, name="dispatch")
class AlipayNotifyView(View):
    """支付宝异步通知：匿名可访问，但必须验签 + 校验 app_id/金额/状态。"""

    def post(self, request):
        # 不用 request.POST：GBK 编码的通知会被 Django 判为非法 UTF-8 而直接 400
        params = alipay_service.parse_notify(request.body, request.META.get("CONTENT_TYPE", ""))
        if not params:
            return HttpResponse("failure", content_type="text/plain")

        ok, reason = alipay_service.verify_notify(params)
        if not ok:
            logger.warning("支付宝通知验签不通过: %s", reason)
            return HttpResponse("failure", content_type="text/plain")

        app_id = params.get("app_id")
        if app_id != str(getattr(settings, "ALIPAY_APP_ID", "")):
            logger.warning("支付宝通知 app_id 不匹配: %s", app_id)
            return HttpResponse("failure", content_type="text/plain")

        trade_status = params.get("trade_status")
        if trade_status not in alipay_service.TRADE_SUCCESS_STATUSES:
            # 非成功状态直接确认，避免支付宝重复推送
            return HttpResponse("success", content_type="text/plain")

        try:
            order_service.handle_payment_success(
                params.get("out_trade_no"),
                params.get("trade_no"),
                params.get("total_amount"),
            )
        except BillingError as exc:
            logger.error("支付宝通知入账失败: %s", exc.message)
            return HttpResponse("failure", content_type="text/plain")
        except Exception as exc:  # noqa: BLE001
            logger.exception("支付宝通知处理异常: %s", exc)
            return HttpResponse("failure", content_type="text/plain")

        return HttpResponse("success", content_type="text/plain")


class AdminGrantView(APIView):
    """管理员补发额度。"""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not request.user.is_superuser:
            return ErrorResponse(msg="仅超级管理员可补发额度", code=403, status=403)
        try:
            user = Users.objects.get(id=request.data.get("user_id"))
        except Users.DoesNotExist:
            return ErrorResponse(msg="用户不存在", code=404, status=404)
        try:
            quota = int(request.data.get("quota", 0))
            valid_days = int(request.data.get("valid_days", 30))
        except (TypeError, ValueError):
            return ErrorResponse(msg="次数或有效期不正确", code=400, status=400)
        if quota <= 0:
            return ErrorResponse(msg="补发次数必须大于 0", code=400, status=400)
        grant, _ = quota_service.grant_quota(
            user,
            source=QuotaGrant.SOURCE_ADMIN,
            quota=quota,
            valid_days=valid_days,
            dedup_key=None,
            remark=request.data.get("remark") or f"管理员 {request.user.username} 补发",
        )
        return DetailResponse(data={"grant_id": grant.id, "remaining_quota": grant.remaining_quota})


class AdminRefundView(APIView):
    """管理员退款：撤销订单未消费额度。"""

    permission_classes = [IsAuthenticated]

    def post(self, request, order_no):
        if not request.user.is_superuser:
            return ErrorResponse(msg="仅超级管理员可退款", code=403, status=403)
        order = PaymentOrder.objects.filter(order_no=order_no).first()
        if order is None:
            return ErrorResponse(msg="订单不存在", code=404, status=404)
        try:
            order = order_service.refund_order(
                order, reason=request.data.get("reason") or "管理员退款"
            )
        except BillingError as exc:
            return _error_response(exc)
        except alipay_service.AlipayError as exc:
            return ErrorResponse(msg=f"退款失败：{exc}", code=400, status=400)
        return DetailResponse(data=order_service.order_payload(order))
