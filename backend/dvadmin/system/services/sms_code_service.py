"""短信验证码的生成、限流与一次性校验（Redis 缓存）。"""
import logging
import re
import secrets

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

MOBILE_RE = re.compile(r"^1[3-9]\d{9}$")
# 与短信模板文案保持一致（模板写的是 15 分钟内有效）
CODE_TTL_SECONDS = 900
CODE_LENGTH = 6
MAX_VERIFY_FAILS = 5


class SmsCodeError(Exception):
    """验证码相关业务错误。"""


def normalize_mobile(mobile):
    if mobile is None:
        return ""
    value = str(mobile).strip().replace(" ", "").replace("-", "")
    if value.startswith("+86"):
        value = value[3:]
    elif value.startswith("0086"):
        value = value[4:]
    return value


def validate_mobile(mobile):
    if not MOBILE_RE.match(mobile or ""):
        raise SmsCodeError("手机号格式不正确")


def _limit(key, limit, ttl):
    try:
        current = cache.incr(key)
    except ValueError:
        cache.add(key, 1, ttl)
        current = 1
    if current > limit:
        raise SmsCodeError("操作过于频繁，请稍后再试")


def send_code(mobile, ip=None):
    """生成并发送 6 位验证码，返回是否 mock 模式。"""
    validate_mobile(mobile)

    # 单手机号 60 秒冷却
    if not cache.add(f"sms:interval:{mobile}", 1, timeout=60):
        raise SmsCodeError("验证码已发送，请 60 秒后再试")
    _limit(f"sms:hour:mobile:{mobile}", int(getattr(settings, "SMS_HOURLY_LIMIT", 5)), 3600)
    _limit(f"sms:day:mobile:{mobile}", int(getattr(settings, "SMS_DAILY_LIMIT", 10)), 86400)
    if ip:
        _limit(f"sms:hour:ip:{ip}", int(getattr(settings, "SMS_IP_HOURLY_LIMIT", 20)), 3600)

    code = "".join(str(secrets.randbelow(10)) for _ in range(CODE_LENGTH))
    cache.set(f"sms:code:{mobile}", code, timeout=CODE_TTL_SECONDS)
    cache.delete(f"sms:fail:{mobile}")

    from dvadmin.system.services import sms_service

    sms_service.send_verify_code(mobile, code)
    return sms_service.is_mock(), code


def verify_code(mobile, code):
    """校验并一次性消费验证码。"""
    validate_mobile(mobile)
    code = str(code or "").strip()
    if not code:
        raise SmsCodeError("请输入短信验证码")

    key = f"sms:code:{mobile}"
    stored = cache.get(key)
    if not stored:
        raise SmsCodeError("验证码已过期，请重新获取")
    if str(stored) != code:
        fail_key = f"sms:fail:{mobile}"
        try:
            fails = cache.incr(fail_key)
        except ValueError:
            cache.add(fail_key, 1, CODE_TTL_SECONDS)
            fails = 1
        if fails >= MAX_VERIFY_FAILS:
            cache.delete(key)
            cache.delete(fail_key)
            raise SmsCodeError("验证码错误次数过多，请重新获取")
        raise SmsCodeError("短信验证码不正确")

    cache.delete(key)
    cache.delete(f"sms:fail:{mobile}")
    return True
