# -*- coding: utf-8 -*-
import logging
import os
import re
import threading
from datetime import timedelta
from io import BytesIO
from mimetypes import guess_type
from urllib.parse import unquote, urlparse

from application import dispatch
from minio import Minio
from minio.error import S3Error
from rest_framework.exceptions import ValidationError

logger = logging.getLogger(__name__)


def _config_enabled(value):
    return str(value).lower() in ("1", "true", "yes", "on")


def percentage(consumed_bytes, total_bytes):
    if total_bytes:
        rate = int(100 * (float(consumed_bytes) / float(total_bytes)))
        print("\r{0}% ".format(rate), end="")


def get_minio_bucket():
    return dispatch.get_system_config_values("file_storage.minio_bucket") or "zhongjian"


# Minio 客户端按配置缓存复用：每次新建客户端意味着新建 urllib3 连接池，
# 导出等批量下载场景下每张图都要重新 TLS 握手，串行放大导出耗时。
# Minio 客户端内部是线程安全的连接池，可跨线程共享；配置变更时按新配置元组重建。
_MINIO_CLIENT_CACHE = {}
_MINIO_CLIENT_LOCK = threading.Lock()


def get_minio_client():
    endpoint = dispatch.get_system_config_values("file_storage.minio_endpoint")
    access_key = dispatch.get_system_config_values("file_storage.minio_access_key")
    secret_key = dispatch.get_system_config_values("file_storage.minio_secret_key")
    secure = _config_enabled(dispatch.get_system_config_values("file_storage.minio_secure"))
    key = (endpoint, access_key, secret_key, secure)
    client = _MINIO_CLIENT_CACHE.get(key)
    if client is not None:
        return client
    with _MINIO_CLIENT_LOCK:
        client = _MINIO_CLIENT_CACHE.get(key)
        if client is None:
            client = Minio(
                endpoint=endpoint,
                access_key=access_key,
                secret_key=secret_key,
                secure=secure,
            )
            _MINIO_CLIENT_CACHE[key] = client
    return client


def build_minio_object_name(file_name):
    path_prefix = dispatch.get_system_config_values("file_storage.minio_path") or ""
    path_prefix = path_prefix.strip("/")
    if path_prefix:
        return f"{path_prefix}/{file_name}"
    return str(file_name)


def is_http_url(value):
    return str(value).startswith(("http://", "https://"))


def get_preview_headers(object_name):
    content_type = guess_type(object_name)[0] or "application/octet-stream"
    filename = os.path.basename(object_name)
    return {
        "response-content-type": content_type,
        "response-content-disposition": f'inline; filename="{filename}"',
    }


def normalize_minio_object_name(value):
    if not value:
        return ""

    object_name = unquote(str(value).strip())
    if not is_http_url(object_name):
        return object_name.lstrip("/")

    parsed = urlparse(object_name)
    path = unquote(parsed.path).lstrip("/")
    bucket = get_minio_bucket()
    bucket_prefix = f"{bucket}/"
    if path.startswith(bucket_prefix):
        return path[len(bucket_prefix):]
    return object_name


def minio_upload(file, file_name):
    """
    Upload to a private MinIO bucket and return only the object key.

    The database should store this key, for example credit/2026/xxx.pdf.
    API serializers can call minio_get_object_url() when a temporary access
    URL is needed.
    """
    try:
        file.seek(0)
        file_read = file.read()
    except Exception:
        file_read = file

    if not file:
        raise ValidationError("请上传文件")

    object_name = build_minio_object_name(file_name)
    bucket_name = get_minio_bucket()

    try:
        minio_client = get_minio_client()
        if not minio_client.bucket_exists(bucket_name):
            minio_client.make_bucket(bucket_name)

        minio_client.put_object(
            bucket_name=bucket_name,
            object_name=object_name,
            data=BytesIO(file_read),
            length=len(file_read),
            content_type=guess_type(file_name)[0] or "application/octet-stream",
        )

        return object_name

    except S3Error as e:
        logger.exception("MinIO上传错误: object_name=%s, bucket=%s", object_name, bucket_name)
        return None
    except Exception as e:
        logger.exception("MinIO上传未知错误: object_name=%s", object_name)
        return None


def minio_upload_file(local_path, object_name=None, content_type=None):
    """
    Upload a local file to the private MinIO bucket and return the object key.
    """
    object_name = object_name or build_minio_object_name(os.path.basename(local_path))
    object_name = object_name.replace("\\", "/").lstrip("/")
    bucket_name = get_minio_bucket()

    try:
        minio_client = get_minio_client()
        if not minio_client.bucket_exists(bucket_name):
            minio_client.make_bucket(bucket_name)

        minio_client.fput_object(
            bucket_name=bucket_name,
            object_name=object_name,
            file_path=local_path,
            content_type=content_type or guess_type(local_path)[0] or "application/octet-stream",
        )
        return object_name
    except S3Error as e:
        logger.exception("MinIO文件上传错误: local_path=%s, object_name=%s", local_path, object_name)
        return None
    except Exception as e:
        logger.exception("MinIO文件上传未知错误: local_path=%s, object_name=%s", local_path, object_name)
        return None


def minio_get_object_url(object_name, expires=timedelta(hours=1), preview=True):
    """
    Convert a DB stored object key to a temporary access URL.

    Existing rows may already store old MinIO URLs; when possible, convert
    those URLs back to object keys before signing them.
    """
    if not object_name:
        return ""

    object_name = normalize_minio_object_name(object_name)
    if is_http_url(object_name):
        return object_name
    try:
        response_headers = get_preview_headers(object_name) if preview else None
        return get_minio_client().presigned_get_object(
            bucket_name=get_minio_bucket(),
            object_name=object_name,
            expires=expires,
            response_headers=response_headers,
        )
    except Exception as e:
        logger.exception("MinIO预签名链接生成失败: object_name=%s", object_name)
        return ""


# 兼容 `![]( {url} )`（LLM 工具生成，括号内有空格）、`![alt](url)`、`![alt](<url>)`
_MD_LINK_RE = re.compile(r"(!\[[^\]]*\]\s*\(\s*<?)([^)\s>]+)(>?\s*\))")

# 文件名中的 UUID（FileList.file_url 恒为 media/<uuid><原名> 形式）
_UUID_RE = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", re.IGNORECASE)


def _correct_object_key_by_uuid(path: str):
    """按链接路径中的 UUID 反查 FileList，返回数据库里正确的对象键。

    背景：LLM 写正文时可能把 URL/文件名抄错（如"认证"→"讨证"，UTF-8 字节 A4→A8），
    导致签名后仍指向不存在的对象。这里用 UUID（对象名中唯一且 LLM 一般不会抄错）反查
    数据库记录，用数据库里正确的 file_url 重新签名，保证链接指向真实对象。
    查不到 UUID 或记录时返回 None，由调用方退回原路径签名。
    """
    m = _UUID_RE.search(path or "")
    if not m:
        return None
    from dvadmin.system.models import FileList
    try:
        hit = FileList.objects.filter(file_url__contains=m.group(1)).first()
    except Exception:
        return None
    if hit and hit.file_url:
        return normalize_minio_object_name(hit.file_url)
    return None


def _is_minio_path(src: str) -> bool:
    """判断一个 src/href 是否应走 MinIO 签名。

    规则：data: URI、空串、以及非本 MinIO endpoint 的 http(s) 链接返回 False；
    其余（/media/...、media/xxx、本 endpoint 上的 http(s) URL）返回 True。
    """
    u = (src or "").strip()
    if not u or u.lower().startswith("data:"):
        return False
    parsed = urlparse(u)
    if parsed.scheme in ("http", "https"):
        from application import dispatch
        endpoint = dispatch.get_system_config_values("file_storage.minio_endpoint") or ""
        host = parsed.netloc
        # 仅处理本 MinIO endpoint 上的链接
        if not endpoint:
            return False
        return host == endpoint or host.endswith(endpoint)
    return True


def _sign_one_link(src: str, expires=timedelta(days=7), preview=False) -> str:
    """对单个链接签名：返回预签名 URL；无法识别/非 MinIO 时返回原值。"""
    u = (src or "").strip()
    if not u or u.lower().startswith("data:"):
        return u
    parsed = urlparse(u)
    bucket = get_minio_bucket()
    if parsed.scheme in ("http", "https"):
        from application import dispatch
        endpoint = dispatch.get_system_config_values("file_storage.minio_endpoint") or ""
        host = parsed.netloc
        if endpoint and host != endpoint and not host.endswith(endpoint):
            return u
        path = unquote(parsed.path).lstrip("/")
        if not path:
            return u
        # 去掉 URL 里的 bucket 前缀得到对象键
        object_key = path
        bucket_prefix = f"{bucket}/"
        if path.startswith(bucket_prefix):
            object_key = path[len(bucket_prefix):]
        # 用数据库里的真实对象名校正（LLM 可能抄错文件名，如 认→讨）
        correct = _correct_object_key_by_uuid(path)
        if correct:
            object_key = correct
        return minio_get_object_url(object_key, expires=expires, preview=preview) or u
    # 无 scheme：对象键形式（media/xxx 等），仅 minio 引擎且非本地绝对路径时签名
    from application import dispatch
    file_engine = dispatch.get_system_config_values("file_storage.file_engine") or 'local'
    if file_engine == 'minio' and not u.startswith("/"):
        correct = _correct_object_key_by_uuid(u)
        if correct:
            u = correct
        return minio_get_object_url(u, expires=expires, preview=preview) or u
    return u


def sign_minio_links_in_markdown(md: str, expires=timedelta(days=7), preview=False) -> str:
    """把 markdown 正文里所有 MinIO 文件链接统一（重新）签名。

    解决 LLM 写正文时把预签名 URL 简化为裸 URL / 裸对象键，导致附件无法访问的问题。
    覆盖三种存储形式：
    - 完整 URL：http://<endpoint>/<bucket>/media/xxx.png（无论是否已带旧签名参数，都会重新签名）
    - 对象键：media/xxx.png（file_engine=minio 时）
    - 已签名 URL：同样重新签名，保证不过期

    非 MinIO 链接（外部 URL、/media/ 本地路径、data: URI）保持原样。
    """
    if not md:
        return md

    return _MD_LINK_RE.sub(
        lambda m: m.group(1) + _sign_one_link(m.group(2), expires=expires, preview=preview) + m.group(3),
        md,
    )


def sign_media_links(content, expires=timedelta(days=7), preview=False):
    """统一签名入口：按内容类型分派 HTML 与 markdown。

    - HTML（命中 looks_like_html）：遍历 <img src> 与 <a href>，对命中
      _is_minio_path 的链接调用 _sign_one_link 签名；
    - 其它：走原 sign_minio_links_in_markdown（行为不变）。
    """
    if not content:
        return content
    from credit_library.services.docx_to_html import looks_like_html
    if looks_like_html(content):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(content, "html.parser")
        changed = False
        for tag in soup.find_all(["img", "a"]):
            src = tag.get("src") or tag.get("href")
            if src and _is_minio_path(src):
                new = _sign_one_link(src, expires=expires, preview=preview)
                if tag.name == "img" or tag.get("src"):
                    tag["src"] = new
                else:
                    tag["href"] = new
                changed = True
        return str(soup) if changed else content
    return sign_minio_links_in_markdown(content, expires=expires, preview=preview)


def minio_open_object(object_name):
    """
    Return a MinIO response stream for a stored object key.
    Caller should close/release the response when finished.
    """
    return get_minio_client().get_object(get_minio_bucket(), normalize_minio_object_name(object_name))


def minio_list_objects(prefix):
    """
    List object keys under a MinIO prefix.
    """
    prefix = normalize_minio_object_name(prefix).rstrip("/")
    try:
        objects = get_minio_client().list_objects(
            get_minio_bucket(),
            prefix=f"{prefix}/",
            recursive=True,
        )
        return [obj.object_name for obj in objects]
    except Exception as e:
        print(f"MinIO对象列表获取失败: {e}")
        return []


def minio_download_object(object_name, local_path):
    """
    Download a MinIO object key to a local file path.
    """
    try:
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        get_minio_client().fget_object(
            get_minio_bucket(),
            normalize_minio_object_name(object_name),
            local_path,
        )
        return local_path
    except Exception as e:
        print(f"MinIO对象下载失败: {e}")
        return None
