"""阿里云短信发送封装（RPC 签名，直接使用 requests + hmac，不引入额外 SDK）。

配置项：
- SMS_PROVIDER：aliyun（生产）/ mock（仅本地开发）
- SMS_ACCESS_KEY_ID / SMS_ACCESS_KEY_SECRET
- SMS_SIGN_NAME / SMS_TEMPLATE_CODE / SMS_REGION
短信验证码只出现在发送请求里，不写日志、不回传前端（mock 模式除外）。
"""
import base64
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timezone as dt_timezone
from urllib.parse import quote

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

API_ENDPOINT = "https://dysmsapi.aliyuncs.com/"


class SmsError(Exception):
    """短信发送失败。"""


def _cfg(name, default=""):
    return getattr(settings, name, default) or default


def _percent_encode(value):
    return quote(str(value), safe="~")


def _signature(params, access_secret):
    canonicalized = "&".join(
        f"{_percent_encode(key)}={_percent_encode(params[key])}"
        for key in sorted(params)
    )
    string_to_sign = "GET&%2F&" + _percent_encode(canonicalized)
    digest = hmac.new(
        (access_secret + "&").encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def provider():
    return str(_cfg("SMS_PROVIDER", "aliyun")).strip().lower()


def is_mock():
    return provider() == "mock"


def send_verify_code(mobile, code):
    """发送登录验证码。失败抛 SmsError，由调用方转成业务提示。"""
    mode = provider()
    if mode == "mock":
        # 仅开发环境：不真实发送，验证码由接口在 DEBUG 下回传给前端便于联调
        logger.warning("SMS_PROVIDER=mock，跳过真实短信发送 mobile=%s", mobile)
        return {"provider": "mock"}

    if mode != "aliyun":
        raise SmsError("短信服务配置不正确")

    access_key_id = _cfg("SMS_ACCESS_KEY_ID")
    access_secret = _cfg("SMS_ACCESS_KEY_SECRET")
    sign_name = _cfg("SMS_SIGN_NAME")
    template_code = _cfg("SMS_TEMPLATE_CODE")
    if not all([access_key_id, access_secret, sign_name, template_code]):
        raise SmsError("短信服务未配置")

    params = {
        "AccessKeyId": access_key_id,
        "Action": "SendSms",
        "Format": "JSON",
        "RegionId": _cfg("SMS_REGION", "cn-hangzhou"),
        "PhoneNumbers": mobile,
        "SignName": sign_name,
        "SignatureMethod": "HMAC-SHA1",
        "SignatureNonce": uuid.uuid4().hex,
        "SignatureVersion": "1.0",
        "TemplateCode": template_code,
        "TemplateParam": json.dumps({"code": code}, ensure_ascii=False),
        "Timestamp": datetime.now(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "Version": "2017-05-25",
    }
    params["Signature"] = _signature(params, access_secret)

    try:
        response = requests.get(
            API_ENDPOINT, params=params, timeout=int(_cfg("SMS_TIMEOUT", 10))
        )
        payload = response.json()
    except Exception as exc:  # noqa: BLE001
        logger.error("短信网关请求失败 mobile=%s error=%s", mobile, exc)
        raise SmsError("短信发送失败，请稍后重试")

    if payload.get("Code") != "OK":
        logger.error(
            "短信发送失败 mobile=%s code=%s message=%s",
            mobile,
            payload.get("Code"),
            payload.get("Message"),
        )
        raise SmsError(payload.get("Message") or "短信发送失败")
    return {"provider": "aliyun", "biz_id": payload.get("BizId")}
