"""支付宝开放平台网关封装（RSA2 签名，直接用 cryptography 实现，不引入额外 SDK）。

密钥通过配置注入，禁止写入仓库：
- ALIPAY_APP_PRIVATE_KEY：应用私钥（PEM 文本、裸 base64 或文件路径均可）
- ALIPAY_PUBLIC_KEY：支付宝公钥（PEM 文本、裸 base64 或文件路径均可）
"""
import base64
import json
import logging
import re
import time
import uuid
from datetime import datetime
from urllib.parse import parse_qsl

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.conf import settings

logger = logging.getLogger(__name__)

SUCCESS_CODE = "10000"
TRADE_SUCCESS_STATUSES = ("TRADE_SUCCESS", "TRADE_FINISHED")
TRADE_NOT_EXIST_CODE = "ACQ.TRADE_NOT_EXIST"

# 沙箱网关会把少量请求 302 到内网域名（公网解析不到），属瞬时故障，重试即可恢复
GATEWAY_ATTEMPTS = 3
# 网络异常会被超时放大耗时，只多试一次
GATEWAY_NETWORK_ATTEMPTS = 2
GATEWAY_BACKOFF_SECONDS = 0.4
# 通知体未声明 charset 时的兜底解码顺序
NOTIFY_ENCODINGS_FALLBACK = ("utf-8", "gbk")
# 沙箱偶尔会回这类业务错误（本质是网关抖动），重试一次多能成功
BUSINESS_ATTEMPTS = 2
TRANSIENT_BUSINESS_CODES = ("isv.invalid-signature", "invalid-signature", "system-error")
TRANSIENT_BUSINESS_KEYWORDS = ("验签出错", "系统繁忙", "请稍后重试")


def _is_transient_business_error(node):
    """判断业务错误是否值得重试。"""
    if str(node.get("sub_code") or "").strip().lower() in TRANSIENT_BUSINESS_CODES:
        return True
    text = f"{node.get('sub_msg') or ''}{node.get('msg') or ''}"
    return any(keyword in text for keyword in TRANSIENT_BUSINESS_KEYWORDS)


class AlipayError(Exception):
    """支付宝调用或验签失败。"""

    def __init__(self, message, sub_code=""):
        super().__init__(message)
        self.message = message
        self.sub_code = sub_code or ""


def _cfg(name, default=""):
    return getattr(settings, name, default) or default


def _gateway():
    return _cfg(
        "ALIPAY_GATEWAY",
        "https://openapi-sandbox.dl.alipaydev.com/gateway.do"
        if _cfg("ALIPAY_SANDBOX", False)
        else "https://openapi.alipay.com/gateway.do",
    )


def _load_pem(value, is_private):
    """把配置值规范成 PEM 文本，支持文件路径与裸 base64。"""
    if not value:
        raise AlipayError("支付宝密钥未配置")
    value = str(value).strip()
    if "BEGIN" in value:
        return value
    try:
        with open(value, "r", encoding="utf-8") as fh:
            content = fh.read()
        if "BEGIN" in content:
            return content
    except OSError:
        pass
    body = "\n".join(value[i:i + 64] for i in range(0, len(value), 64))
    header = "PRIVATE KEY" if is_private else "PUBLIC KEY"
    return f"-----BEGIN {header}-----\n{body}\n-----END {header}-----"


def _private_key():
    pem = _load_pem(_cfg("ALIPAY_APP_PRIVATE_KEY"), is_private=True)
    return serialization.load_pem_private_key(pem.encode("utf-8"), password=None)


def _public_key():
    pem = _load_pem(_cfg("ALIPAY_PUBLIC_KEY"), is_private=False)
    return serialization.load_pem_public_key(pem.encode("utf-8"))


def _sign(params):
    """请求签名：除 sign 外全部参数参与（含 sign_type）。"""
    content = "&".join(
        f"{key}={value}"
        for key, value in sorted(params.items())
        if key != "sign" and value is not None and value != ""
    )
    signature = _private_key().sign(
        content.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256()
    )
    return base64.b64encode(signature).decode("utf-8")


def verify_notify(params):
    """异步通知验签：除 sign、sign_type 外全部参数参与。返回 (ok, reason)。

    拼好的待验签串必须按通知声明的 charset 编码（沙箱常为 GBK），固定用 UTF-8
    会让含中文的 subject 等字段算出不同摘要，导致“通知到了但验签不过”。
    """
    data = {key: value for key, value in params.items() if key not in ("sign", "sign_type")}
    sign = params.get("sign")
    if not sign:
        return False, "缺少签名"
    content = "&".join(
        f"{key}={value}"
        for key, value in sorted(data.items())
        if value is not None and value != ""
    )
    encoding = str(params.get("charset") or "utf-8").strip() or "utf-8"
    try:
        content_bytes = content.encode(encoding)
    except (LookupError, UnicodeEncodeError):
        logger.warning("支付宝通知 charset=%s 无法编码，回退 UTF-8", encoding)
        content_bytes = content.encode("utf-8", "replace")
    try:
        _public_key().verify(
            base64.b64decode(sign),
            content_bytes,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
    except Exception as exc:  # noqa: BLE001 - 验签失败统一转成业务错误
        logger.warning(
            "支付宝通知验签失败 charset=%s content_len=%s out_trade_no=%s error=%s",
            encoding,
            len(content_bytes),
            params.get("out_trade_no"),
            exc.__class__.__name__,
        )
        return False, "验签失败"
    return True, ""


def _post_gateway(params, method):
    """POST 网关并返回 JSON，对瞬时故障做有限重试。

    沙箱环境会把请求 302 重定向到阿里内网域名，跟随后必然解析失败，
    因此禁止跟随跳转，并把这类故障当作可重试错误处理。
    """
    url = _gateway()
    timeout = int(_cfg("ALIPAY_TIMEOUT", 15))
    last_error = "支付宝网关请求失败"
    for attempt in range(GATEWAY_ATTEMPTS):
        if attempt:
            time.sleep(GATEWAY_BACKOFF_SECONDS * attempt)
        try:
            response = requests.post(url, data=params, timeout=timeout, allow_redirects=False)
        except requests.RequestException as exc:
            logger.error("支付宝网关请求失败 method=%s error=%s", method, exc)
            if attempt >= GATEWAY_NETWORK_ATTEMPTS - 1:
                raise AlipayError("支付宝网关请求失败") from exc
            continue
        if 300 <= response.status_code < 400:
            last_error = "支付宝网关返回重定向，沙箱环境瞬时异常"
            logger.error(
                "支付宝网关重定向 method=%s status=%s location=%s",
                method,
                response.status_code,
                (response.headers.get("Location") or "-")[:120],
            )
            continue
        try:
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = "支付宝网关响应异常"
            logger.error("支付宝网关响应异常 method=%s error=%s", method, exc)
            if attempt >= GATEWAY_NETWORK_ATTEMPTS - 1:
                raise AlipayError(last_error) from exc
    raise AlipayError(last_error)


def _declared_charset(value):
    """从 body 或 Content-Type 里抓 charset 声明。"""
    if not value:
        return ""
    if isinstance(value, str):
        value = value.encode("latin-1", "replace")
    match = re.search(rb"charset[=:]\s*\"?([A-Za-z0-9_\-]+)", value, re.IGNORECASE)
    return match.group(1).decode("ascii", "ignore").strip() if match else ""


def parse_notify(raw, content_type=""):
    """按通知自带的 charset 解析表单体，返回参数字典。

    支付宝异步通知可能是 GBK 编码，而 Django 的 ``request.POST`` 只按 UTF-8
    解码，遇到非 UTF-8 字节会抛 SuspiciousOperation 直接回 400，验签和入账逻辑
    根本得不到执行，所以这里自己读原始 body 解码。
    """
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "replace")
    # charset 以通知参数为准，Content-Type 声明次之，都没有再 UTF-8 → GBK 兜底
    candidates = [_declared_charset(raw), _declared_charset(content_type)]
    candidates.extend(NOTIFY_ENCODINGS_FALLBACK)

    encodings = list(dict.fromkeys(item for item in (str(x).strip() for x in candidates) if item))
    fallback = {}
    for encoding in encodings:
        try:
            # 先按 charset 把 body 解成 str，再解 %XX 转义（仍需用同一编码），
            # 直接传 bytes 给 parse_qsl 会得到 bytes 键值
            params = dict(parse_qsl(raw.decode(encoding), keep_blank_values=True, encoding=encoding))
        except (UnicodeDecodeError, LookupError, ValueError):
            continue
        if not params:
            continue
        if params.get("sign"):
            # 正常通知必带 sign，用它确认这一轮编码解对了
            return params
        fallback = fallback or params
    return fallback


def _request_params(method, biz_content=None, extra=None):
    """组装并签名公共请求参数。"""
    params = {
        "app_id": _cfg("ALIPAY_APP_ID"),
        "method": method,
        "format": "JSON",
        "charset": "utf-8",
        "sign_type": "RSA2",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "version": "1.0",
    }
    if biz_content:
        # ensure_ascii=True 不可改回 False：中文原样进 x-www-form-urlencoded body 时，
        # 网关按自己的口径解码，得到的字符串与我们签名的不一致，会回
        # isv.invalid-signature「验签出错，请确认charset参数放在了URL查询字符串中」。
        # 转义成 \uXXXX 后整段为纯 ASCII，网关 JSON 解析仍还原成中文，subject 不受影响。
        params["biz_content"] = json.dumps(
            biz_content, ensure_ascii=True, separators=(",", ":")
        )
    if extra:
        params.update({key: value for key, value in extra.items() if value})
    params["sign"] = _sign(params)
    return params


def _execute(method, biz_content=None, extra=None):
    """调用网关，对沙箱瞬时业务错误重试一次。"""
    params = _request_params(method, biz_content, extra)
    node = {}
    for attempt in range(BUSINESS_ATTEMPTS):
        if attempt:
            time.sleep(GATEWAY_BACKOFF_SECONDS * attempt)
        payload = _post_gateway(params, method)
        node = payload.get(method.replace(".", "_") + "_response") or {}
        if node.get("code") == SUCCESS_CODE:
            return node
        if not _is_transient_business_error(node):
            break
        logger.warning(
            "支付宝返回瞬时业务错误 method=%s attempt=%s sub_code=%s sub_msg=%s",
            method,
            attempt + 1,
            node.get("sub_code"),
            node.get("sub_msg"),
        )

    message = node.get("sub_msg") or node.get("msg") or "支付宝返回失败"
    logger.error(
        "支付宝接口返回失败 method=%s code=%s msg=%s sub_code=%s",
        method,
        node.get("code"),
        node.get("msg"),
        node.get("sub_code"),
    )
    raise AlipayError(message, sub_code=node.get("sub_code") or "")


def precreate(order_no, amount, subject, expire_minutes=30):
    """当面付预下单，返回二维码内容。"""
    biz = {
        "out_trade_no": order_no,
        "total_amount": f"{amount:.2f}",
        "subject": subject,
        "timeout_express": f"{int(expire_minutes)}m",
    }
    node = _execute(
        "alipay.trade.precreate",
        biz,
        {"notify_url": _cfg("ALIPAY_NOTIFY_URL")},
    )
    qr_code = node.get("qr_code")
    if not qr_code:
        raise AlipayError("支付宝未返回二维码")
    return qr_code


def query(order_no):
    """查询交易状态。"""
    return _execute("alipay.trade.query", {"out_trade_no": order_no})


def close(order_no):
    """关闭未支付交易。"""
    return _execute("alipay.trade.close", {"out_trade_no": order_no})


def refund(order_no, amount, out_request_no=None):
    """原路退款。"""
    biz = {
        "out_trade_no": order_no,
        "refund_amount": f"{amount:.2f}",
        "out_request_no": out_request_no or uuid.uuid4().hex[:32],
    }
    return _execute("alipay.trade.refund", biz)
