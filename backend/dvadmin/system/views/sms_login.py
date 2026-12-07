"""手机号短信验证码登录：手机号不存在时自动注册。

安全约定：
- 发送接口必须通过图形验证码（系统配置开启时），并有手机号/IP 限流；
- 验证码 15 分钟有效、一次性消费、最多错 5 次；
- 自动注册使用不可用密码，只能走短信登录，不会生成可猜的密码账号。
"""
import logging
from datetime import datetime, timedelta

from captcha.views import CaptchaStore
from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from application import dispatch
from billing.models import QuotaGrant
from dvadmin.system.models import MobileAccount, Users
from dvadmin.system.services import default_role_service, sms_code_service
from dvadmin.system.services.sms_code_service import SmsCodeError
from dvadmin.utils.json_response import DetailResponse, ErrorResponse
from dvadmin.utils.request_util import get_request_ip, save_login_log
from dvadmin.utils.validator import CustomValidationError

logger = logging.getLogger(__name__)


def sms_login_enabled():
    return bool(getattr(settings, "SMS_LOGIN_ENABLED", False))


def _validate_image_captcha(request):
    """与账号密码登录保持同一套图形验证码规则。"""
    if not dispatch.get_system_config_values("base.captcha_state"):
        return
    captcha = request.data.get("captcha")
    captcha_key = request.data.get("captchaKey")
    if not captcha:
        raise CustomValidationError("验证码不能为空")
    image_code = CaptchaStore.objects.filter(id=captcha_key).first()
    five_minutes_ago = datetime.now() - timedelta(minutes=5)
    if image_code and five_minutes_ago > image_code.expiration:
        image_code.delete()
        raise CustomValidationError("验证码过期")
    if image_code and (image_code.response == captcha or image_code.challenge == captcha):
        image_code.delete()
        return
    if image_code:
        image_code.delete()
    raise CustomValidationError("图片验证码错误")


class SmsConfigView(APIView):
    """登录页读取短信登录开关，用于控制页签展示。"""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return DetailResponse(data={"enabled": sms_login_enabled()})


class SendSmsCodeView(APIView):
    """发送短信验证码。"""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        if not sms_login_enabled():
            return ErrorResponse(msg="短信登录未开启", code=400, status=400)
        mobile = sms_code_service.normalize_mobile(request.data.get("mobile"))
        try:
            _validate_image_captcha(request)
            is_mock, code = sms_code_service.send_code(
                mobile, ip=get_request_ip(request)
            )
        except CustomValidationError as exc:
            return ErrorResponse(msg=str(exc), code=400, status=400)
        except SmsCodeError as exc:
            return ErrorResponse(msg=str(exc), code=400, status=400)
        except Exception as exc:  # noqa: BLE001 - 短信网关异常统一提示
            logger.error("发送短信验证码失败 mobile=%s error=%s", mobile, exc)
            return ErrorResponse(msg="短信发送失败，请稍后重试", code=400, status=400)

        data = {"mobile": mobile, "expires_in": sms_code_service.CODE_TTL_SECONDS}
        # 仅 mock + DEBUG 时回传，方便本地联调；生产永不返回验证码
        if is_mock and settings.DEBUG:
            data["dev_code"] = code
        return DetailResponse(data=data, msg="验证码已发送")


def _get_or_create_user(mobile):
    """按手机号取用户；不存在则自动注册。返回 (user, is_new_user)。"""
    binding = (
        MobileAccount.objects.select_related("user").filter(mobile=mobile).first()
    )
    if binding is not None:
        return binding.user, False

    legacy = Users.objects.filter(mobile=mobile).order_by("id").first()
    if legacy is None:
        legacy = Users.objects.filter(username=mobile).order_by("id").first()
    if legacy is not None:
        try:
            MobileAccount.objects.create(mobile=mobile, user=legacy)
        except IntegrityError:
            pass
        return legacy, False

    try:
        with transaction.atomic():
            user = Users(
                username=mobile,
                mobile=mobile,
                name=mobile,
                user_type=1,
                is_active=True,
            )
            user.set_unusable_password()
            user.save()
            MobileAccount.objects.create(mobile=mobile, user=user)
    except IntegrityError:
        binding = (
            MobileAccount.objects.select_related("user").filter(mobile=mobile).first()
        )
        if binding is not None:
            return binding.user, False
        raise
    return user, True


def _grant_new_user_quota(user):
    """新客额度只发一次（dedup_key 保证）。"""
    from billing.services import quota_service

    quota = int(getattr(settings, "BILLING_NEW_USER_QUOTA", 1))
    valid_days = int(getattr(settings, "BILLING_NEW_USER_VALID_DAYS", 30))
    if quota <= 0:
        return
    quota_service.grant_quota(
        user,
        source=QuotaGrant.SOURCE_NEW_USER,
        quota=quota,
        valid_days=valid_days,
        remark="新用户注册赠送",
    )


def _build_login_payload(user, is_new_user):
    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "username": user.username,
        "name": user.name,
        "userId": user.id,
        "avatar": user.avatar,
        "user_type": user.user_type,
        "pwd_change_count": user.pwd_change_count,
        "role_info": list(user.role.values("id", "name", "key")),
        "is_new_user": is_new_user,
    }


class SmsLoginView(APIView):
    """短信验证码登录 / 自动注册。"""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        if not sms_login_enabled():
            return ErrorResponse(msg="短信登录未开启", code=400, status=400)

        mobile = sms_code_service.normalize_mobile(request.data.get("mobile"))
        code = request.data.get("code")
        try:
            sms_code_service.verify_code(mobile, code)
        except SmsCodeError as exc:
            return ErrorResponse(msg=str(exc), code=400, status=400)

        try:
            user, is_new_user = _get_or_create_user(mobile)
        except Exception as exc:  # noqa: BLE001
            logger.exception("手机号登录创建用户失败 mobile=%s error=%s", mobile, exc)
            return ErrorResponse(msg="登录失败，请稍后重试", code=400, status=400)

        if not user.is_active:
            return ErrorResponse(msg="账号已被锁定,联系管理员解锁", code=400, status=400)

        if is_new_user:
            try:
                role = default_role_service.ensure_business_role()
                default_role_service.assign_role(user, role)
            except Exception as exc:  # noqa: BLE001 - 角色授权失败不能阻断登录
                logger.error("新用户默认角色授权失败 user=%s error=%s", user.id, exc)
            try:
                _grant_new_user_quota(user)
            except Exception as exc:  # noqa: BLE001
                logger.error("新用户额度发放失败 user=%s error=%s", user.id, exc)

        user.login_error_count = 0
        user.save(update_fields=["login_error_count"])

        request.user = user
        try:
            save_login_log(request=request)
        except Exception as exc:  # noqa: BLE001 - 日志失败不影响登录
            logger.warning("短信登录日志记录失败 user=%s error=%s", user.id, exc)

        payload = _build_login_payload(user, is_new_user)
        return DetailResponse(data=payload, msg="请求成功")
