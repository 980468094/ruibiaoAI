"""支付链路容错测试：通知编码、网关瞬时故障、超时关单资金安全。

覆盖四类线上踩过的坑：
1. 支付宝异步通知是 GBK 编码，用 request.POST 会被 Django 判为非法 UTF-8 直接 400；
2. 沙箱网关偶发 302 跳内网域名，属瞬时故障，应重试而不是废单；
3. 超时关单前必须查一次支付宝，否则已付款但通知丢失的订单会被关掉、钱收了额度不发；
4. biz_content 里的中文必须转义成 ASCII，否则网关解出的值与签名的值不一致，
   回 isv.invalid-signature「验签出错」。
"""
import base64
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock
from urllib.parse import parse_qsl, urlencode

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from requests.models import RequestEncodingMixin

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from billing.models import BillingProduct, PaymentOrder
from billing.services import alipay_service, order_service
from dvadmin.system.models import Users


def _form_body(fields, encoding):
    """按指定编码生成 application/x-www-form-urlencoded 请求体。"""
    return urlencode(fields, encoding=encoding).encode("ascii")


def _notify_fields(order_no, **extra):
    fields = {
        "notify_time": "2026-11-23 09:54:12",
        "notify_type": "trade_status_sync",
        "app_id": str(getattr(settings, "ALIPAY_APP_ID", "") or "2021000000000000"),
        "trade_status": "TRADE_SUCCESS",
        "out_trade_no": order_no,
        "trade_no": "2026112322001403890512617908",
        "total_amount": "69.90",
        "subject": "睿标AI 月卡",
        "sign": "FAKE_SIGN",
        "sign_type": "RSA2",
    }
    fields.update(extra)
    return fields


class NotifyEncodingTests(TestCase):
    """异步通知请求体解析。"""

    def test_parse_notify_decodes_gbk_body(self):
        body = _form_body(_notify_fields("ZD-GBK-0001", charset="GBK"), "gbk")
        params = alipay_service.parse_notify(body)
        self.assertEqual(params.get("subject"), "睿标AI 月卡")
        self.assertEqual(params.get("out_trade_no"), "ZD-GBK-0001")

    def test_parse_notify_falls_back_to_content_type_charset(self):
        body = _form_body(_notify_fields("ZD-GBK-0002"), "gbk")
        params = alipay_service.parse_notify(
            body, "application/x-www-form-urlencoded; charset=GBK"
        )
        self.assertEqual(params.get("subject"), "睿标AI 月卡")

    def test_parse_notify_decodes_utf8_body(self):
        body = _form_body(_notify_fields("ZD-UTF-0001", charset="utf-8"), "utf-8")
        params = alipay_service.parse_notify(body)
        self.assertEqual(params.get("subject"), "睿标AI 月卡")
        self.assertEqual(params.get("out_trade_no"), "ZD-UTF-0001")

    def test_parse_notify_keeps_unsigned_params_for_diagnosis(self):
        fields = _notify_fields("ZD-NOSIGN-0001", charset="GBK")
        fields.pop("sign")
        params = alipay_service.parse_notify(_form_body(fields, "gbk"))
        self.assertEqual(params.get("out_trade_no"), "ZD-NOSIGN-0001")
        self.assertNotIn("sign", params)

    def test_notify_view_settles_gbk_body(self):
        """GBK 通知要能进到账逻辑，而不是被 Django 400 挡在门外。"""
        order = _make_order("ZD-VIEW-0001")
        captured = {}

        def fake_success(order_no, trade_no, total_amount):
            captured.update(order_no=order_no, trade_no=trade_no, total_amount=total_amount)
            return order, True

        body = _form_body(
            _notify_fields(order.order_no, charset="GBK", total_amount=str(order.total_amount)),
            "gbk",
        )
        with mock.patch.object(alipay_service, "verify_notify", return_value=(True, "")), \
                mock.patch.object(order_service, "handle_payment_success", side_effect=fake_success):
            response = self.client.post(
                reverse("billing-alipay-notify"),
                data=body,
                content_type="application/x-www-form-urlencoded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode(), "success")
        self.assertEqual(captured.get("order_no"), order.order_no)
        self.assertEqual(captured.get("trade_no"), "2026112322001403890512617908")

    def test_notify_view_survives_raw_gbk_bytes(self):
        """真实通知体里是未转义的 GBK 字节，整段不是合法 UTF-8。

        ApiLoggingMiddleware 在视图之前读 request.POST，这里必须不被它挡成 400。
        """
        fields = _notify_fields("ZD-RAW-0001", charset="GBK")
        body = (
            b"charset=GBK&app_id=" + fields["app_id"].encode()
            + b"&out_trade_no=ZD-RAW-0001&trade_status=TRADE_SUCCESS&sign=FAKE&subject="
            + "睿标AI 月卡".encode("gbk")
        )
        try:
            body.decode("utf-8")
            self.fail("用例构造错误：请求体应当不是合法 UTF-8")
        except UnicodeDecodeError:
            pass

        with mock.patch.object(alipay_service, "verify_notify", return_value=(True, "")), \
                mock.patch.object(
                    order_service, "handle_payment_success", return_value=(None, True)
                ):
            response = self.client.post(
                reverse("billing-alipay-notify"),
                data=body,
                content_type="application/x-www-form-urlencoded",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(alipay_service.parse_notify(body).get("subject"), "睿标AI 月卡")


class NotifySignatureTests(TestCase):
    """验签串必须按通知声明的 charset 编码，否则中文 subject 会让摘要对不上。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def _notify_params(self, order_no):
        return {
            "charset": "GBK",
            "app_id": "2021000000000000",
            "out_trade_no": order_no,
            "trade_status": "TRADE_SUCCESS",
            "subject": "睿标AI 季卡",
            "total_amount": "199.90",
        }

    def _sign(self, params, encoding):
        data = {k: v for k, v in params.items() if k not in ("sign", "sign_type") and v}
        content = "&".join(f"{k}={data[k]}" for k in sorted(data))
        signature = self.key.sign(content.encode(encoding), padding.PKCS1v15(), hashes.SHA256())
        return base64.b64encode(signature).decode()

    def test_gbk_notify_verifies_when_signed_in_gbk(self):
        params = self._notify_params("ZD-SIGN-0001")
        params["sign"] = self._sign(params, "gbk")
        with mock.patch.object(alipay_service, "_public_key", return_value=self.key.public_key()):
            ok, reason = alipay_service.verify_notify(params)
        self.assertTrue(ok, reason)

    def test_utf8_signature_rejected_for_gbk_notify(self):
        """回归旧行为：固定按 UTF-8 验签会把 GBK 通知拒掉。"""
        params = self._notify_params("ZD-SIGN-0002")
        params["sign"] = self._sign(params, "utf-8")
        with mock.patch.object(alipay_service, "_public_key", return_value=self.key.public_key()):
            ok, reason = alipay_service.verify_notify(params)
        self.assertFalse(ok)
        self.assertEqual(reason, "验签失败")


class GatewayTransientFailureTests(TestCase):
    """网关瞬时故障重试。"""

    @staticmethod
    def _redirect():
        return mock.Mock(
            status_code=302,
            headers={"Location": "http://antbuservice.stable.alipay.net/pub/userNotLogin.htm"},
        )

    @staticmethod
    def _ok(payload):
        response = mock.Mock(status_code=200, headers={})
        response.raise_for_status.return_value = None
        response.json.return_value = payload
        return response

    def test_redirect_is_retried_and_succeeds(self):
        ok = self._ok(
            {"alipay_trade_query_response": {"code": "10000", "trade_status": "WAIT_BUYER_PAY"}}
        )
        with mock.patch.object(alipay_service.requests, "post", side_effect=[self._redirect(), ok]) as post, \
                mock.patch.object(alipay_service.time, "sleep") as sleep:
            node = alipay_service.query("ZD-RETRY-0001")

        self.assertEqual(node["trade_status"], "WAIT_BUYER_PAY")
        self.assertEqual(post.call_count, 2)
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        sleep.assert_called()

    def test_persistent_redirect_raises(self):
        with mock.patch.object(alipay_service.requests, "post", return_value=self._redirect()), \
                mock.patch.object(alipay_service.time, "sleep"):
            with self.assertRaises(alipay_service.AlipayError):
                alipay_service.query("ZD-RETRY-0002")

    def test_business_error_carries_sub_code(self):
        response = self._ok(
            {
                "alipay_trade_query_response": {
                    "code": "40004",
                    "msg": "Business Failed",
                    "sub_code": "ACQ.TRADE_NOT_EXIST",
                    "sub_msg": "交易不存在",
                }
            }
        )
        with mock.patch.object(alipay_service.requests, "post", return_value=response):
            with self.assertRaises(alipay_service.AlipayError) as ctx:
                alipay_service.query("ZD-NOT-EXIST-0001")

        self.assertEqual(ctx.exception.sub_code, alipay_service.TRADE_NOT_EXIST_CODE)

    @staticmethod
    def _business_error(sub_code, sub_msg, method="alipay.trade.precreate"):
        return GatewayTransientFailureTests._ok(
            {
                method.replace(".", "_") + "_response": {
                    "code": "40004",
                    "msg": "Business Failed",
                    "sub_code": sub_code,
                    "sub_msg": sub_msg,
                }
            }
        )

    def test_transient_business_error_is_retried_once(self):
        """沙箱偶发「验签出错」类错误应重试一次，而不是直接废单。"""
        fail = self._business_error("invalid-signature", "验签出错，请确认charset参数放在了URL查询字符串中")
        ok = self._ok(
            {"alipay_trade_precreate_response": {"code": "10000", "qr_code": "https://qr.alipay.com/bax1"}}
        )
        with mock.patch.object(alipay_service.requests, "post", side_effect=[fail, ok]) as post, \
                mock.patch.object(alipay_service.time, "sleep"):
            qr = alipay_service.precreate("ZD-BIZ-0001", Decimal("69.90"), "月卡 x1")

        self.assertEqual(qr, "https://qr.alipay.com/bax1")
        self.assertEqual(post.call_count, 2)

    def test_deterministic_business_error_is_not_retried(self):
        fail = self._business_error("ACQ.TRADE_NOT_EXIST", "交易不存在", method="alipay.trade.query")
        with mock.patch.object(alipay_service.requests, "post", return_value=fail) as post:
            with self.assertRaises(alipay_service.AlipayError) as ctx:
                alipay_service.query("ZD-BIZ-0002")

        self.assertEqual(post.call_count, 1)
        self.assertEqual(ctx.exception.sub_code, alipay_service.TRADE_NOT_EXIST_CODE)

    def test_transient_business_error_exhausted_raises(self):
        fail = self._business_error("invalid-signature", "验签出错")
        with mock.patch.object(alipay_service.requests, "post", return_value=fail) as post, \
                mock.patch.object(alipay_service.time, "sleep"):
            with self.assertRaises(alipay_service.AlipayError):
                alipay_service.precreate("ZD-BIZ-0003", Decimal("69.90"), "月卡 x1")

        self.assertEqual(post.call_count, alipay_service.BUSINESS_ATTEMPTS)


class ExpiredOrderSettlementTests(TestCase):
    """超时订单收尾：先查支付宝再决定入账或关闭。"""

    def test_paid_order_is_settled_instead_of_closed(self):
        order = _make_order("ZD-EXP-0001")
        node = {
            "trade_status": "TRADE_SUCCESS",
            "trade_no": "2026112322001403890500000001",
            "total_amount": str(order.total_amount),
        }
        with mock.patch.object(alipay_service, "query", return_value=node):
            closed = order_service.settle_or_close_expired(order)

        order.refresh_from_db()
        self.assertEqual(order.status, PaymentOrder.STATUS_PAID)
        self.assertEqual(order.trade_no, "2026112322001403890500000001")
        self.assertFalse(closed)

    def test_unpaid_order_is_closed(self):
        order = _make_order("ZD-EXP-0002")
        with mock.patch.object(
            alipay_service, "query", return_value={"trade_status": "WAIT_BUYER_PAY"}
        ):
            closed = order_service.settle_or_close_expired(order)

        order.refresh_from_db()
        self.assertEqual(order.status, PaymentOrder.STATUS_CLOSED)
        self.assertTrue(closed)

    def test_missing_trade_is_closed(self):
        order = _make_order("ZD-EXP-0003")
        error = alipay_service.AlipayError(
            "交易不存在", sub_code=alipay_service.TRADE_NOT_EXIST_CODE
        )
        with mock.patch.object(alipay_service, "query", side_effect=error):
            closed = order_service.settle_or_close_expired(order)

        order.refresh_from_db()
        self.assertEqual(order.status, PaymentOrder.STATUS_CLOSED)
        self.assertTrue(closed)

    def test_gateway_failure_keeps_order_pending(self):
        order = _make_order("ZD-EXP-0004")
        with mock.patch.object(
            alipay_service, "query", side_effect=alipay_service.AlipayError("支付宝网关请求失败")
        ):
            closed = order_service.settle_or_close_expired(order)

        order.refresh_from_db()
        self.assertEqual(order.status, PaymentOrder.STATUS_PENDING)
        self.assertFalse(closed)


class CreateOrderFailureTests(TestCase):
    """预下单失败不能把订单判死。"""

    def test_precreate_failure_keeps_order_pending(self):
        user = _make_user("precreate_fail")
        product = _make_product("addon_fail")
        with mock.patch.object(
            alipay_service, "precreate", side_effect=alipay_service.AlipayError("支付宝网关请求失败")
        ):
            with self.assertRaises(order_service.BillingError):
                order_service.create_order(user, product.code)

        order = PaymentOrder.objects.get(user=user, product=product)
        self.assertEqual(order.status, PaymentOrder.STATUS_PENDING)
        self.assertIn("预下单失败", order.description or "")


def _make_user(username):
    return Users.objects.create(username=username, name=username)


def _make_product(code, product_type=BillingProduct.TYPE_MAIN):
    return BillingProduct.objects.create(
        code=code,
        name=f"{code}测试商品",
        product_type=product_type,
        price=Decimal("69.90"),
        quota=2,
        valid_days=30,
    )


def _make_order(order_no, user=None, product=None):
    user = user or _make_user(f"user_{order_no[-6:]}")
    product = product or _make_product(f"prod_{order_no[-6:]}")
    return PaymentOrder.objects.create(
        order_no=order_no,
        user=user,
        product=product,
        product_code=product.code,
        product_name=product.name,
        product_type=product.product_type,
        unit_price=product.price,
        quota_per_unit=product.quota,
        valid_days=product.valid_days,
        quantity=1,
        total_amount=product.price,
        channel=PaymentOrder.CHANNEL_ALIPAY,
        status=PaymentOrder.STATUS_PENDING,
        expire_time=timezone.now() - timedelta(minutes=1),
    )


class BizContentEncodingTests(TestCase):
    """biz_content 含中文时的传输编码：必须是纯 ASCII，否则网关验签不过。"""

    BIZ = {
        "out_trade_no": "20261123133534646555",
        "total_amount": "36.90",
        "subject": "加油包 1 次 x1",
        "timeout_express": "30m",
    }

    def _params(self, biz_content):
        return alipay_service._request_params(
            "alipay.trade.precreate", biz_content, {"notify_url": "http://example.com/notify/"}
        )

    def test_biz_content_is_pure_ascii(self):
        params = self._params(self.BIZ)
        self.assertTrue(params["biz_content"].isascii())
        # 中文以 \uXXXX 传输，网关 JSON 解析后仍还原成原字
        self.assertIn("\\u", params["biz_content"])
        self.assertEqual(json.loads(params["biz_content"])["subject"], self.BIZ["subject"])

    def test_gateway_sees_exactly_what_we_signed(self):
        """按 requests 真正发出的 body 解回来重算，签名必须能对上。"""
        params = self._params(self.BIZ)
        body = RequestEncodingMixin._encode_params(params)
        self.assertTrue(all(ord(char) < 128 for char in body))
        received = dict(parse_qsl(body, keep_blank_values=True))
        sign = received.pop("sign")
        self.assertEqual(alipay_service._sign(received), sign)

    def test_escaped_value_survives_charset_mismatch(self):
        """纯 ASCII 的 biz_content 不管网关按哪种编码解 %XX 都不会变。"""
        escaped = json.dumps(self.BIZ, ensure_ascii=True, separators=(",", ":"))
        for gateway_charset in ("utf-8", "gbk", "latin-1"):
            body = urlencode({"biz_content": escaped}, encoding=gateway_charset)
            got = dict(parse_qsl(body, keep_blank_values=True, encoding=gateway_charset))
            self.assertEqual(got["biz_content"], escaped)

    def test_raw_chinese_breaks_when_gateway_decodes_other_charset(self):
        """反证：中文原样百分号编码时，网关不按 UTF-8 解就会得到另一个签名基准。"""
        raw = json.dumps(self.BIZ, ensure_ascii=False, separators=(",", ":"))
        body = urlencode({"biz_content": raw}, encoding="utf-8")
        gbk_view = dict(parse_qsl(body, keep_blank_values=True, encoding="gbk"))
        self.assertNotEqual(gbk_view["biz_content"], raw)
