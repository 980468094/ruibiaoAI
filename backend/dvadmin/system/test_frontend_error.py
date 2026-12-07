# -*- coding: utf-8 -*-
"""
前端错误上报端点回归测试 — POST /api/system/frontend_error/

覆盖：匿名上报、带 JWT 上报（附用户名）、超长字段截断、非 dict body 容错。
"""
import logging

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from dvadmin.system.views.frontend_error import (
    _MAX_EXTRA_JSON,
    _MAX_MESSAGE,
    _MAX_STACK,
)

FRONTEND_ERROR_URL = "/api/system/frontend_error/"


class FrontendErrorViewTest(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_anonymous_report_logged(self):
        """匿名（含登录页）上报也接收并落日志。"""
        with self.assertLogs("frontend", level="ERROR") as cm:
            resp = self.client.post(
                FRONTEND_ERROR_URL,
                {"message": "boom", "stack": "Error: boom", "url": "http://x/zd/login"},
                format="json",
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["code"], 2000)
        self.assertIn("前端错误上报", cm.output[0])
        self.assertIn("anonymous", cm.output[0])
        self.assertIn("boom", cm.output[0])

    def test_authenticated_report_carries_username(self):
        """带 JWT 上报时日志附用户名。"""
        user = get_user_model().objects.create_user(username="reporter", password="test123456")
        self.client.force_authenticate(user=user)
        with self.assertLogs("frontend", level="ERROR") as cm:
            resp = self.client.post(
                FRONTEND_ERROR_URL, {"message": "组件渲染崩了"}, format="json"
            )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("user=reporter", cm.output[0])

    def test_oversized_fields_truncated(self):
        """超长字段被截断，防止恶意大 payload 刷爆日志。"""
        with self.assertLogs("frontend", level="ERROR") as cm:
            resp = self.client.post(
                FRONTEND_ERROR_URL,
                {
                    "message": "m" * (_MAX_MESSAGE + 500),
                    "stack": "s" * (_MAX_STACK + 500),
                    "url": "u" * (_MAX_MESSAGE + 500),
                    "extra": {"k": "v"},
                },
                format="json",
            )
        self.assertEqual(resp.status_code, 200)
        output = cm.output[0]
        # 截断后恰好 _MAX_MESSAGE / _MAX_STACK 个连续字符，且全文未包含更长版本
        self.assertIn("m" * _MAX_MESSAGE, output)
        self.assertNotIn("m" * (_MAX_MESSAGE + 1), output)
        self.assertIn("s" * _MAX_STACK, output)
        self.assertNotIn("s" * (_MAX_STACK + 1), output)

    def test_extra_serialized_and_truncated(self):
        """extra 序列化后截断到上限。"""
        with self.assertLogs("frontend", level="ERROR") as cm:
            resp = self.client.post(
                FRONTEND_ERROR_URL,
                {"message": "x", "extra": {"k": "e" * (_MAX_EXTRA_JSON + 100)}},
                format="json",
            )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("e" * 10, cm.output[0])  # 有内容
        self.assertNotIn("e" * (_MAX_EXTRA_JSON + 100), cm.output[0])  # 已截断

    def test_non_dict_body_tolerated(self):
        """body 不是 dict（如 list/字符串）也不 500。"""
        with self.assertLogs("frontend", level="ERROR"):
            resp = self.client.post(FRONTEND_ERROR_URL, ["not", "a", "dict"], format="json")
        self.assertEqual(resp.status_code, 200)

    def test_noop_get_rejected(self):
        """GET 不允许（只收 POST）。平台异常处理器统一包成 HTTP 200 + code=4000。"""
        resp = self.client.get(FRONTEND_ERROR_URL)
        self.assertEqual(resp.data["code"], 4000)


class ExceptionHandlerLoggingTest(TestCase):
    """CustomExceptionHandler 各分支日志覆盖（只验日志，不改响应行为）。"""

    def test_authentication_failed_logs_warning(self):
        from dvadmin.utils.exception import CustomExceptionHandler
        from rest_framework.exceptions import AuthenticationFailed

        with self.assertLogs("dvadmin.utils.exception", level="WARNING") as cm:
            CustomExceptionHandler(AuthenticationFailed("invalid token"), {"request": None})
        self.assertTrue(any("鉴权失败" in o for o in cm.output))

    def test_http404_logs_info(self):
        from dvadmin.utils.exception import CustomExceptionHandler
        from django.http import Http404

        with self.assertLogs("dvadmin.utils.exception", level="INFO") as cm:
            CustomExceptionHandler(Http404(), {"request": None})
        self.assertTrue(any("接口地址不正确" in o for o in cm.output))

    def test_validation_error_logs_warning(self):
        from dvadmin.utils.exception import CustomExceptionHandler
        from rest_framework.exceptions import ValidationError

        with self.assertLogs("dvadmin.utils.exception", level="WARNING") as cm:
            CustomExceptionHandler(ValidationError({"name": ["该字段是必填项。"]}), {"request": None})
        self.assertTrue(any("请求校验失败" in o for o in cm.output))
