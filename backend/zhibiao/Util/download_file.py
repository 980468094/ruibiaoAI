import os
import shutil
from urllib.parse import urlparse, unquote

import requests

from application.settings import MEDIA_ROOT


def _resolve_local_path(source):
    """把库中存的本地相对路径解析为绝对路径（支持 media/ 前缀、反斜杠混用）"""
    local_path = source
    if not os.path.isabs(local_path):
        normalized = local_path.lstrip("/").replace("\\", "/")
        if normalized.startswith("media/"):
            local_path = os.path.join(MEDIA_ROOT, normalized[len("media/"):])
    return local_path


def download_file(url, save_path=os.path.join("media/", "downloads")):
    """
    Download or copy a file to a local working directory.

    同时支持两种存储引擎（FileList.engine）：
    - local: 本地 media 路径如 media/files/...（兼容 URL 编码的文件名）
    - minio: 对象 key 如 credit/2026/xxx.pdf，或 http/https 临时预签名 URL
    """
    if not url:
        return False

    os.makedirs(save_path, exist_ok=True)

    source = str(url)
    parsed = urlparse(source)

    if not parsed.scheme:
        # 本地模式优先：库里存的文件名可能是 URL 编码的（%E4%B8%9C...），
        # 磁盘上实际是解码后的中文名，需分别尝试原始值与 unquote 后的路径
        for candidate in (source, unquote(source)):
            local_path = _resolve_local_path(candidate)
            if os.path.exists(local_path):
                filename = os.path.basename(local_path)
                target_path = os.path.join(save_path, filename)
                shutil.copyfile(local_path, target_path)
                return target_path

        # 本地不存在则按 MinIO 对象 key 直接下载（比预签名+HTTP 更可靠）
        from dvadmin.utils.minio_storage import minio_download_object
        object_key = source.lstrip("/").replace("\\", "/")
        filename = os.path.basename(unquote(object_key))
        target_path = os.path.join(save_path, filename)
        if minio_download_object(object_key, target_path):
            return target_path
        return False

    # http/https：外部 URL 或 MinIO 预签名链接，直接 HTTP 下载
    filename = os.path.basename(unquote(parsed.path)) or "downloaded_file"
    target_path = os.path.join(save_path, filename)
    response = requests.get(source, timeout=60)
    if response.status_code == 200:
        with open(target_path, "wb") as file:
            file.write(response.content)
            return target_path
    return False
