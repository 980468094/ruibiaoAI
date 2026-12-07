"""解析结果缓存：按文件内容 sha256 复用云端解析结果。

MinerU 云 API 解析一份招标文件要经历 上传→排队→轮询→下载，耗时以分钟计；
同一文件重试、二次分析时直接复用缓存，省掉整轮云端开销。缓存按内容哈希
寻址，天然跨任务/跨用户共享；键里带解析器版本，升级解析逻辑后旧缓存自动
失效。写入用 临时文件 + os.replace 原子替换，并发写同一哈希不会产生半截
文件（最多重复算一次，读到的一定是完整内容）。

缓存目录默认 backend/data/parse_cache（不放在 MEDIA_ROOT 下，避免被静态
服务直接暴露），可用环境变量 PARSE_CACHE_DIR 覆盖。
"""
import hashlib
import json
import logging
import os
import tempfile
import time

logger = logging.getLogger(__name__)

# 解析器版本：变更（更换引擎/关键参数）时递增，旧缓存自动失效
PARSER_VERSION = "v1"


def _default_cache_dir() -> str:
    try:
        from django.conf import settings
        base_dir = str(getattr(settings, "BASE_DIR", "") or "")
    except Exception:
        base_dir = ""
    if not base_dir:
        # application/util/parse_cache.py → backend/
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base_dir, "data", "parse_cache")


def _cache_dir() -> str:
    base = os.getenv("PARSE_CACHE_DIR") or _default_cache_dir()
    os.makedirs(base, exist_ok=True)
    return base


def file_sha256(path: str) -> str:
    """流式计算文件 sha256（解析文件可达数百 MB，不能整读进内存）。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _entry_prefix(sha: str) -> str:
    return f"{PARSER_VERSION}-{sha}"


def get_cached_markdown(sha: str):
    """按内容哈希取缓存的 markdown 文本；未命中返回 None。缓存异常按未命中处理。"""
    path = os.path.join(_cache_dir(), f"{_entry_prefix(sha)}.md")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None
    except OSError:
        logger.warning("读取解析缓存失败(按未命中处理): %s", path, exc_info=True)
        return None


def store_markdown(sha: str, md: str, source_name: str = "") -> None:
    """原子写入缓存；空结果不缓存。任何失败只记日志，不影响解析主流程。"""
    if not md:
        return
    cache_dir = _cache_dir()
    prefix = _entry_prefix(sha)
    fd, tmp_path = tempfile.mkstemp(prefix=f"{prefix}.", suffix=".tmp", dir=cache_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(md)
        os.replace(tmp_path, os.path.join(cache_dir, f"{prefix}.md"))
    except OSError:
        logger.warning("写入解析缓存失败(不影响解析): sha=%s", sha, exc_info=True)
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return
    # 元数据仅供运维排查（来源文件名/写入时间），写失败无所谓
    try:
        with open(os.path.join(cache_dir, f"{prefix}.json"), "w", encoding="utf-8") as f:
            json.dump({
                "source_name": source_name,
                "parser_version": PARSER_VERSION,
                "stored_at": time.time(),
            }, f, ensure_ascii=False)
    except OSError:
        logger.debug("解析缓存元数据写入失败: sha=%s", sha, exc_info=True)
