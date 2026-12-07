import os
import shutil
import requests
from urllib.parse import urlparse, unquote

from application.settings import MEDIA_ROOT


def get_storage_engine():
    """获取文件统一存储引擎（与文件上传接口 file_storage.file_engine 保持一致）。"""
    from application import dispatch
    return dispatch.get_system_config_values("file_storage.file_engine") or "local"


def download_file(url, save_path=os.path.join("media/", "downloads")):
    """
    下载文件并保存到指定路径
    """
    if not url:
        return False

    os.makedirs(save_path, exist_ok=True)

    source = str(url)
    parsed = urlparse(source)

    if not parsed.scheme:
        local_path = source
        if not os.path.isabs(local_path):
            normalized = local_path.lstrip("/").replace("\\", "/")
            if normalized.startswith("media/"):
                local_path = os.path.join(MEDIA_ROOT, normalized[len("media/"):])

        if os.path.exists(local_path):
            filename = os.path.basename(local_path)
            target_path = os.path.join(save_path, filename)
            shutil.copyfile(local_path, target_path)
            return target_path

        from dvadmin.utils.minio_storage import minio_get_object_url
        source = minio_get_object_url(source)
        parsed = urlparse(source)
        if not source or not parsed.scheme:
            return False
    else:
        from dvadmin.utils.minio_storage import minio_get_object_url
        source = minio_get_object_url(source)
        parsed = urlparse(source)

    filename = unquote(os.path.basename(parsed.path))
    target_path = os.path.join(save_path, filename)
    response = requests.get(source, timeout=60)
    if response.status_code == 200:
        with open(target_path, 'wb') as file:
            file.write(response.content)
            return target_path
    return False
