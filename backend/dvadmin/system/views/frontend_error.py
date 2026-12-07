# -*- coding: utf-8 -*-
"""
前端错误上报 — POST /api/system/frontend_error/

前端 utils/logger.ts 捕获全局异常（Vue errorHandler / window.onerror /
unhandledrejection）后 fire-and-forget 上报到这里，统一落盘到
logs/server.log + logs/error.log（logger 名 "frontend" 走根 logger 的
file/error handler）。

设计约束：
- AllowAny：匿名（含登录页白屏）也要能报错；带 JWT 时附用户名便于回溯
- 只写日志不落库：无迁移、无模型，日志量由前端去重窗口 + 单会话上限控制
- payload 全部截断：防止恶意大 body 刷爆日志文件
"""
import json
import logging

from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from dvadmin.utils.json_response import DetailResponse

logger = logging.getLogger("frontend")

# 各字段最大长度（字符）
_MAX_MESSAGE = 2000
_MAX_STACK = 8000
_MAX_URL = 500
_MAX_EXTRA_JSON = 2000


def _clip(value, limit):
    """截断为安全长度，非字符串先转字符串。"""
    if value is None:
        return ""
    text = str(value)
    return text[:limit] if len(text) > limit else text


class FrontendErrorView(APIView):
    """前端错误上报入口 — POST /api/system/frontend_error/"""

    permission_classes = [AllowAny]

    def post(self, request):
        body = request.data if isinstance(request.data, dict) else {}

        message = _clip(body.get("message"), _MAX_MESSAGE)
        stack = _clip(body.get("stack"), _MAX_STACK)
        url = _clip(body.get("url"), _MAX_URL)
        user_agent = _clip(request.META.get("HTTP_USER_AGENT", ""), _MAX_URL)

        # extra 为任意 JSON 值，序列化后截断
        try:
            extra = json.dumps(body.get("extra"), ensure_ascii=False)[:_MAX_EXTRA_JSON]
        except (TypeError, ValueError):
            extra = ""

        # 带 JWT 时 request.user 为真实用户，否则 AnonymousUser
        user = getattr(request, "user", None)
        username = getattr(user, "username", "") if (user and user.is_authenticated) else "anonymous"

        logger.error(
            "前端错误上报: user=%s, url=%s, message=%s, extra=%s, ua=%s\nstack=%s",
            username, url, message, extra, user_agent, stack,
        )
        return DetailResponse(msg="ok")
