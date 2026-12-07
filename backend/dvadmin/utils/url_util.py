import hmac
import re
from hashlib import sha256

from django.conf import settings


def get_public_base_url(request=None):
    configured = getattr(settings, "MEDIA_URL_PREFIX", "").rstrip("/")
    if configured:
        return configured
    if request is None:
        return ""
    return request.build_absolute_uri("/").rstrip("/")


def build_public_url(path, request=None):
    if not path:
        return ""
    normalized = str(path)
    if normalized.startswith(("http://", "https://")):
        return normalized
    normalized = normalized.lstrip("/")
    base_url = get_public_base_url(request)
    if base_url:
        return f"{base_url}/{normalized}"
    return f"/{normalized}"


# ===== 文件代理签名（2026-09 P1）=====
# /api/system/file/{id}/proxy/ 此前匿名可按自增 id 枚举读取全部上传文件。
# 现在 proxy 强制校验 ?sig= HMAC 签名：知道 URL 本身即凭证，枚举失效。
# 签名永久有效（正文 HTML 要求长期可用），不绑定时间/用户。
_FILE_PROXY_SIG_PARAM = "sig"
_FILE_PROXY_SIG_LENGTH = 32
# proxy 路径正则：group(1)=路径本身，group(2)=文件 id，group(3)=后续首字符（? & 或结尾）
PROXY_URL_RE = re.compile(r"(/api/system/file/(\d+)/proxy/)(\?|&|$)")


def _file_proxy_signing_key() -> bytes:
    key = getattr(settings, "FILE_PROXY_SIGNING_KEY", None) or settings.SECRET_KEY
    return str(key).encode("utf-8")


def file_proxy_signature(file_id) -> str:
    """文件代理 URL 的 HMAC 签名（32 位 hex，永久有效）"""
    msg = f"file-proxy:{file_id}".encode("utf-8")
    return hmac.new(_file_proxy_signing_key(), msg, sha256).hexdigest()[:_FILE_PROXY_SIG_LENGTH]


def verify_file_proxy_signature(file_id, sig) -> bool:
    if not sig:
        return False
    return hmac.compare_digest(str(sig), file_proxy_signature(file_id))


def append_file_proxy_sig(url: str) -> str:
    """为 proxy URL 追加 sig 参数（幂等：已带 sig 或非 proxy URL 原样返回）"""
    url = str(url)
    match = PROXY_URL_RE.search(url)
    if not match:
        return url
    tail = url[match.end(1):]
    # 已带 query 且其中含 sig= 视为已签名
    if tail.startswith(("?", "&")) and f"{_FILE_PROXY_SIG_PARAM}=" in tail:
        return url
    sep = "&" if tail.startswith(("?", "&")) else "?"
    return f"{url}{sep}{_FILE_PROXY_SIG_PARAM}={file_proxy_signature(match.group(2))}"

