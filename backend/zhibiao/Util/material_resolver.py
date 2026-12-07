"""
标书导出材料解析器

把正文 markdown 里的 `![名称](文件链接)` 解析成可嵌入 docx 的本地绝对路径：
- 图片：直接映射/下载到本地
- PDF：现场用 pypdfium2（PDFium，Apache-2.0/BSD 系宽松许可）转成页图片
  （补零命名 page_01.png…，保证页码顺序），按 md5 缓存去重

设计要点：
- 只在导出时按需转换，不落库、不积累；内容缓存（PDF 页图/下载的图片）跨导出保留
  供重复导出复用，由 cleanup_stale 按 TTL + 总容量上限淘汰，本次导出的临时下载目录
  仍由 cleanup() 即时删除
- 不再依赖资信库导入期的 picture_path 预转图（旧数据不回退，新数据不再产生）
- 解析失败不再静默替换成 `*[label]*`，而是正文放可见标记 `【材料缺失：…】` 并记入报告
- 图片/材料多时导出慢的主因是逐张串行下载+转图：ExportBid 先调
  pre_resolve_materials() 并发预解析全部链接，正文渲染阶段即查即用
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Union
from urllib.parse import unquote, urlsplit

import pypdfium2 as pdfium  # PDFium 绑定，宽松许可（不引入 AGPL）
from bs4 import BeautifulSoup

from application.settings import MEDIA_ROOT

logger = logging.getLogger(__name__)

# 兼容 `![]( {url} )`（LLM 工具生成，括号内有空格）、`![alt](url)`、`![alt](<url>)`
IMG_LINK_RE = re.compile(r"!\[([^\]]*)\]\s*\(\s*(<?)([^)\s>]+)(>?)\s*\)")

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}

# 内容缓存目录（tmp_bid_images/<key>）的保留策略：
# - TTL：目录 mtime 超过该小时数的在每次导出开始时删除（兜底崩溃残留）
# - 容量：全部缓存目录总大小超过上限时按 mtime 从最旧开始淘汰
#   （预签名 URL 每次读取都会重签、url 不稳定，缓存键用 FileList md5sum/id，
#   因此同一份材料跨导出可以稳定命中，重复导出不再重新下载/转图）
CACHE_TTL_HOURS = 72
CACHE_MAX_TOTAL_BYTES = 20 * 1024 ** 3
# 容量淘汰时跳过最近仍在写入的目录（可能正被并发导出使用）
_CACHE_ACTIVE_SECS = 3600


# ---------- 数据记录 ----------

@dataclass
class OkEntry:
    """成功解析的材料。"""

    url: str
    alt: str
    node: str            # 所属章节标题
    kind: str            # 'image' | 'pdf'
    pages: int           # 图片为 1；PDF 为页数
    local_paths: tuple


@dataclass
class MissingEntry:
    """解析失败的材料。"""

    url: str
    alt: str
    node: str
    reason: str


def _media_root() -> Path:
    root = Path(MEDIA_ROOT).expanduser()
    if not root.is_absolute():
        root = (Path.cwd() / root).resolve()
    return root


# ---------- 链接解析 ----------

def _to_fwd(p: Union[str, Path]) -> str:
    """Windows 反斜杠转正斜杠，Pandoc 可读。"""
    return str(Path(p).resolve()).replace(os.sep, "/")


def _resolve_media_to_local(url: str) -> Optional[Path]:
    """把 media/、/media/、extracted/ 开头的链接映射为本地绝对路径；其它返回 None。"""
    src = (url or "").strip().lstrip("/")
    if src.startswith("media/"):
        rel = src[len("media/"):]
    elif src.startswith("extracted/"):
        rel = src
    else:
        return None
    return (_media_root() / Path(unquote(rel).replace("/", os.sep))).resolve()


def lookup_file_list(url: str):
    """按链接反查 FileList（不靠正则猜 .pdf）。"""
    from dvadmin.system.models import FileList

    url = (url or "").strip()
    if not url:
        return None
    candidates = {url, url.lstrip("/"), unquote(url)}
    for c in candidates:
        hit = FileList.objects.filter(file_url=c).first()
        if hit:
            return hit
    # 预签名 URL / 旧数据：去掉 host 与 query 后用 path 尾匹配。
    # 预签名 URL 可能带 bucket 前缀（/<bucket>/<object_key>），逐段去掉最前面的路径段再匹配。
    path = unquote(urlsplit(url).path).lstrip("/")
    if path:
        segments = path.split("/")
        for i in range(len(segments)):
            tail = "/".join(segments[i:])
            if not tail:
                continue
            hit = FileList.objects.filter(file_url__endswith=tail).first()
            if hit:
                return hit
    return None


# 文件代理 URL：/api/system/file/{id}/proxy/。前端手动上传/图库插入正文的图片存的是它；
# 经序列化可能带 host 或 /zd-api/ 前缀，需包含匹配定位内嵌的 FileList id。
_PROXY_PATH_RE = re.compile(r"/api/system/file/(\d+)/proxy/?")


def lookup_file_list_by_proxy(url: str):
    """按代理 URL 内嵌的 FileList id 反查记录（正文图片导出用）。

    手动上传/图库插入的 <img src> 是长期有效代理 URL(/api/system/file/{id}/proxy/)。
    导出时 _resolve_one 只按 file_url 反查匹配不到它，会回退成网络自取且依赖 URL 形态；
    这里直接识别内嵌 id → FileList，导出即可从底层文件(本地 media / minio 对象)解析，
    不丢图、不依赖相对/绝对、不走 requests.get。
    """
    if not url:
        return None
    m = _PROXY_PATH_RE.search(url or "")
    if not m:
        return None
    from dvadmin.system.models import FileList

    try:
        return FileList.objects.filter(id=int(m.group(1))).first()
    except (TypeError, ValueError):
        return None


def classify_material(url: str, file=None, local_path: Optional[Union[str, Path]] = None) -> str:
    """返回 'pdf' | 'image' | 'unknown'。优先级：mime_type -> 扩展名 -> magic bytes。"""
    mime = (file.mime_type or "").lower() if file else ""
    if mime in ("application/pdf", "application/x-pdf"):
        return "pdf"
    if mime.startswith("image/"):
        return "image"
    path = str(local_path) if local_path else urlsplit(url).path
    ext = os.path.splitext(unquote(path).split("?")[0])[1].lower()
    if ext == ".pdf":
        return "pdf"
    if ext in _IMAGE_EXTS:
        return "image"
    if local_path and Path(local_path).exists():
        try:
            with open(local_path, "rb") as f:
                if f.read(5) == b"%PDF-":
                    return "pdf"
        except OSError:
            logger.debug("探测文件类型读取失败: %s", local_path, exc_info=True)
    return "unknown"


# ---------- PDF 转图 ----------

def pdf_to_images_padded(pdf_path: Union[str, Path], out_dir: Union[str, Path]) -> list:
    """PDFium 转页图，补零命名保证字典序=页码序；失败返回 []（不再生成纯白占位图）。"""
    try:
        doc = pdfium.PdfDocument(str(pdf_path))
    except Exception as e:
        logger.error("打开 PDF 失败 %s: %s", pdf_path, e)
        return []
    digits = max(2, len(str(len(doc))))
    out = []
    try:
        for i in range(len(doc)):
            page = doc[i]
            try:
                # scale=2 等价于旧实现 Matrix(2, 2)，即 144 DPI
                bitmap = page.render(scale=2)
                try:
                    image = bitmap.to_pil()
                finally:
                    bitmap.close()
                img = Path(out_dir) / f"page_{i + 1:0{digits}d}.png"
                image.save(str(img))
                out.append(str(img))
            finally:
                page.close()
    except Exception as e:
        logger.error("PDF 转图中断 %s: %s", pdf_path, e)
        return []
    finally:
        doc.close()
    return out


def _content_cache_key(file, url: str) -> str:
    """缓存键：优先源文件 md5，其次 FileList id，否则 url md5。

    content 序列化时 MinIO 链接每次读取都会重新签名（url 带变化的签名参数），
    按 url md5 会导致跨导出永远不命中，因此有 FileList 记录时用其 md5sum/id
    这类稳定标识。
    """
    if file and file.md5sum:
        return file.md5sum
    if file and getattr(file, "id", None):
        return f"fid-{file.id}"
    return hashlib.md5(url.encode("utf-8")).hexdigest()


# ---------- 缓存 + 转换 ----------

def _pdf_pages_from_cache(file, url: str, ctx: "MaterialContext"):
    """只查 PDF 页图缓存（manifest + 页图齐全），不碰源文件；未命中返回 None。"""
    cache_dir = ctx.tmp_root / _content_cache_key(file, url)
    manifest = cache_dir / "manifest.json"
    if not manifest.exists():
        return None
    try:
        pages = json.loads(manifest.read_text(encoding="utf-8"))["pages"]
        resolved = [(cache_dir / p).resolve() for p in pages]
        if all(p.exists() for p in resolved):
            return tuple(_to_fwd(p) for p in resolved)
    except Exception:
        logger.debug("内容缓存 manifest 解析失败，回退重新生成: %s", manifest, exc_info=True)
    return None


def _cached_image(file, url: str, ctx: "MaterialContext"):
    """只查图片内容缓存（cache_dir/material.<ext>）；未命中返回 None。"""
    cache_dir = ctx.tmp_root / _content_cache_key(file, url)
    try:
        hits = sorted(cache_dir.glob("material.*"))
    except OSError:
        return None
    if hits:
        return (_to_fwd(hits[0]),)
    return None


def _cached_convert(source_path: Union[str, Path], file, url: str, ctx: "MaterialContext"):
    """把本地 PDF 转图进缓存目录；命中完整缓存直接复用。返回本地绝对路径元组或 None。

    内容缓存目录跨导出保留（cleanup_stale 按 TTL/容量淘汰），不计入 created_dirs。
    """
    cached = _pdf_pages_from_cache(file, url, ctx)
    if cached:
        return cached
    cache_dir = ctx.tmp_root / _content_cache_key(file, url)
    cache_dir.mkdir(parents=True, exist_ok=True)
    pages = pdf_to_images_padded(source_path, cache_dir)
    if not pages:
        return None
    manifest = cache_dir / "manifest.json"
    manifest.write_text(
        json.dumps({"pages": [os.path.basename(p) for p in pages]}, ensure_ascii=False),
        encoding="utf-8",
    )
    return tuple(_to_fwd(p) for p in pages)


def _download_and_resolve(url: str, file, ctx: "MaterialContext"):
    """下载非本地文件（minio object key / http(s)）并按类型解析。

    先按 mime/扩展名判型并查内容缓存（PDF 页图/图片副本），命中则**完全跳过
    下载**——重复导出对同一份材料零网络 IO；未命中才真正下载并写入缓存。
    """
    from zhibiao.Util.download_file import download_file

    kind = classify_material(url, file)
    if kind == "pdf":
        cached = _pdf_pages_from_cache(file, url, ctx)
    else:
        cached = _cached_image(file, url, ctx)
    if cached:
        return cached

    dl = download_file(url, save_path=str(ctx.download_dir()))
    if not dl:
        logger.error("下载材料失败 url=%s", url)
        return None
    kind = classify_material(url, file, Path(dl))
    if kind == "pdf":
        return _cached_convert(dl, file, url, ctx)
    # 图片：复制进内容缓存目录（跨导出保留复用）
    cache_dir = ctx.tmp_root / _content_cache_key(file, url)
    ext = os.path.splitext(dl)[1] or ".img"
    target = cache_dir / f"material{ext}"
    if not target.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(dl, target)
    return (_to_fwd(target),)


def _material_to_local(url: str, file, ctx: "MaterialContext"):
    """把一条材料链接解析为本地绝对路径元组（图片 1 张，PDF 每页 1 张）。"""
    local = _resolve_media_to_local(url)
    if local and local.exists():
        kind = classify_material(url, file, local)
        if kind != "pdf":
            return (_to_fwd(local),)
        return _cached_convert(local, file, url, ctx)
    return _download_and_resolve(url, file, ctx)


def _resolve_one(url: str, alt: str, node_title: str, ctx: "MaterialContext"):
    url = (url or "").strip()
    if not url:
        return None
    if url in ctx.resolved:
        paths = ctx.resolved[url]
        # 预解析（pre_resolve_materials）只填 ctx.resolved 不记报告；
        # 首次在此命中时用本次的 alt/章节标题补记，保证材料清单归属正确
        if url not in ctx.ok_urls:
            ctx.ok_urls.add(url)
            ctx.ok.append(
                OkEntry(url, alt, node_title,
                        "pdf" if len(paths) > 1 else "image", len(paths), paths)
            )
        return paths
    if url in ctx.failed:
        # 失败结果也去重：同一 URL 多处引用只实际解析一次，不再重复下载重试
        ctx.missing.append(MissingEntry(url, alt, node_title, ctx.failed[url]))
        return None
    try:
        # 优先按 file_url 反查（本地 media/、minio 对象 key、预签名等旧数据）；
        # 代理 URL(/api/system/file/{id}/proxy/)匹配不到 file_url，改按内嵌 id 反查。
        file = lookup_file_list(url) or lookup_file_list_by_proxy(url)
        # 命中代理反查时：用 FileList 的底层 file_url(media 路径/minio 对象 key) 解析，
        # 而不是代理 URL 本身，保证不依赖 URL 相对/绝对、不走网络自取代理。
        resolve_url = file.file_url if (file and file.file_url and _PROXY_PATH_RE.search(url)) else url
        paths = _material_to_local(resolve_url, file, ctx)
        if paths:
            ctx.resolved[url] = paths
            ctx.ok_urls.add(url)
            ctx.ok.append(
                OkEntry(url, alt, node_title,
                        "pdf" if len(paths) > 1 else "image", len(paths), paths)
            )
            return paths
        ctx.failed[url] = "未找到对应文件或下载失败"
        ctx.missing.append(MissingEntry(url, alt, node_title, ctx.failed[url]))
        return None
    except Exception as e:
        logger.exception("解析材料失败 url=%s", url)
        ctx.failed[url] = f"异常: {e}"
        ctx.missing.append(MissingEntry(url, alt, node_title, ctx.failed[url]))
        return None


def _resolve_url_only(url: str, ctx: "MaterialContext") -> None:
    """预解析专用：只填充 ctx.resolved / ctx.failed，不写报告（报告由渲染阶段补记）。"""
    url = (url or "").strip()
    if not url or url in ctx.resolved or url in ctx.failed:
        return
    try:
        file = lookup_file_list(url) or lookup_file_list_by_proxy(url)
        resolve_url = file.file_url if (file and file.file_url and _PROXY_PATH_RE.search(url)) else url
        paths = _material_to_local(resolve_url, file, ctx)
        if paths:
            ctx.resolved[url] = paths
        else:
            ctx.failed[url] = "未找到对应文件或下载失败"
    except Exception as e:
        logger.exception("预解析材料失败 url=%s", url)
        ctx.failed[url] = f"异常: {e}"


def collect_material_urls(items, ctx: Optional["MaterialContext"] = None) -> list:
    """收集全部章节正文里的材料链接（去重、保序），供 pre_resolve_materials 并发解析。

    与 resolve_content_images 的取链接口径一致：
    - HTML：所有 <img src>；<a>/<embed> 仅当反查确认是资信材料 PDF 时
    - Markdown：`![alt](url)` 引用
    """
    from credit_library.services.docx_to_html import looks_like_html

    urls: dict = {}

    def _push(u):
        u = (u or "").strip()
        if not u or u.lower().startswith("data:"):
            return
        urls.setdefault(u, None)

    for item in items:
        content = (item.get("content") or "").strip()
        if not content:
            continue
        if looks_like_html(content):
            soup = BeautifulSoup(content, "html.parser")
            for tag in soup.find_all("img"):
                _push(tag.get("src"))
            for tag in soup.find_all(["a", "embed"]):
                ref = ((tag.get("href") if tag.name == "a" else tag.get("src")) or "").strip()
                if not ref or ref.lower().startswith("data:"):
                    continue
                if _is_material_pdf_ref(ref, ctx):
                    _push(ref)
        else:
            for m in IMG_LINK_RE.finditer(content):
                _push(m.group(3))
    return list(urls)


def pre_resolve_materials(items, ctx: "MaterialContext", max_workers: int = 8) -> int:
    """并发预解析全部章节正文里的材料链接，填充 ctx.resolved。

    图片/材料多时导出慢的主因是渲染阶段逐张串行下载（每张一次 minio/HTTP 往返）
    和 PDF 逐页转图；这里在渲染前用线程池并发完成，下载是 IO 密集，线程即可。
    之后 resolve_content_images 命中 ctx.resolved 直接返回，正文渲染阶段不再有网络 IO。

    返回成功解析的 URL 数。
    """
    urls = collect_material_urls(items, ctx)
    if not urls:
        return 0

    from django.db import close_old_connections

    def _work(u: str):
        try:
            close_old_connections()
            _resolve_url_only(u, ctx)
        finally:
            close_old_connections()

    workers = max(1, min(max_workers, len(urls)))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="mat-resolve") as pool:
        list(pool.map(_work, urls))
    return sum(1 for u in urls if u in ctx.resolved)


def resolve_content_images(text: str, ctx: "MaterialContext", node_title: str = "") -> str:
    """替换正文里全部图片引用。

    - HTML 内容:走 DOM 版本(BeautifulSoup 找 <img src>,分 data-URI/外链/MinIO 三类)
    - Markdown 内容:走原正则版本(替换 `![]()`)

    成功→本地绝对路径(PDF 多页为多行);失败→【材料缺失:…】。
    """
    from credit_library.services.docx_to_html import looks_like_html

    if looks_like_html(text):
        return _resolve_content_images_html(text, ctx, node_title)
    return _resolve_content_images_md(text, ctx, node_title)


def _resolve_content_images_md(text: str, ctx: "MaterialContext", node_title: str = "") -> str:
    """原正则版本:替换 `![]()` 引用。"""

    def _replacer(m):
        alt = m.group(1)
        url = m.group(3).strip()
        if url.lower().startswith("data:"):
            return m.group(0)  # data URI 保持原样
        paths = _resolve_one(url, alt, node_title, ctx)
        if not paths:
            label = alt or os.path.basename(url) or "材料"
            return f"【材料缺失：{label}】"
        return "\n".join(f"![{alt}]({p})" for p in paths)

    return IMG_LINK_RE.sub(_replacer, text)


def _is_material_pdf_ref(ref: str, ctx: Optional["MaterialContext"] = None) -> bool:
    """正文里的这个引用是否指向一条**资信材料 PDF**（而非普通网页链接）。

    必须做材料反查：正文里本来就有普通外链（如「查询网站：…www.gsxt.gov.cn」），
    不能把它们也当成材料换成页图。
    反查要查库，同一文档里同名链接可能反复出现（页眉引导语等），有 ctx 时按 URL 记忆。
    """
    ref = (ref or "").strip()
    if not ref:
        return False
    if ctx is not None:
        cached = ctx.pdf_ref_cache.get(ref)
        if cached is not None:
            return cached
    file = lookup_file_list(ref) or lookup_file_list_by_proxy(ref)
    result = bool(file) and classify_material(ref, file) == "pdf"
    if ctx is not None:
        ctx.pdf_ref_cache[ref] = result
    return result


def _resolve_content_images_html(html: str, ctx: "MaterialContext", node_title: str = "") -> str:
    """DOM 版本:BeautifulSoup 找 <img src>,分三类处理。

    - data URI:保持原样
    - http(s) 外链 / MinIO / media 路径:走 _resolve_one 下载/映射为本地绝对路径
    - 解析失败:替换为 【材料缺失:…】占位(放在 img 所在位置)
    """
    soup = BeautifulSoup(html, "html.parser")
    changed = False
    # 先快照原有的 <img>：下面会把 PDF 链接换成页图 <img>，那些新节点**不能**再进
    # 本轮的 img 循环——它们已经是本地绝对路径，再走一遍 _resolve_one 会下载失败、
    # 被判成【材料缺失】。
    original_imgs = soup.find_all("img")

    # PDF 材料在正文里不是 <img>：
    #   - 新写入的正文把它写成普通链接 `[名称（PDF）](url)`（写作层刻意改写，
    #     因为 pandoc 会把 `![x](y.pdf)` 输出成编辑器渲染不了的 `<embed>`）；
    #   - 旧正文里则直接残留 pandoc 生成的 `<embed src="…pdf">`。
    # 两者都只认 <img> 的旧实现会整个跳过 —— 证书既看不见也进不了 Word。
    for node in soup.find_all(["a", "embed"]):
        ref = ((node.get("href") if node.name == "a" else node.get("src")) or "").strip()
        if not ref or ref.lower().startswith("data:"):
            continue
        if not _is_material_pdf_ref(ref, ctx):
            continue
        label = (node.get_text(strip=True) if node.name == "a" else "") or "材料"
        paths = _resolve_one(ref, label, node_title, ctx)
        if not paths:
            node.replace_with(soup.new_string(f"【材料缺失：{label}】"))
            changed = True
            continue
        first = soup.new_tag("img", src=paths[0], alt=label)
        node.replace_with(first)
        prev = first
        for p in paths[1:]:          # PDF 一页一张
            extra = soup.new_tag("img", src=p, alt=label)
            prev.insert_after(extra)
            prev = extra
        changed = True

    for img in original_imgs:
        src = (img.get("src") or "").strip()
        if not src:
            continue
        # data URI 保持原样
        if src.lower().startswith("data:"):
            continue

        alt = img.get("alt") or ""
        paths = _resolve_one(src, alt, node_title, ctx)
        if not paths:
            label = alt or os.path.basename(src) or "材料"
            img.replace_with(soup.new_string(f"【材料缺失：{label}】"))
            changed = True
            continue
        # 成功:把 <img> 替换为 markdown 图片语法(多页多行),供后续 pandoc -f html 也能读
        # 但 pandoc -f html 本身支持 <img src="file://...">,所以保留原 img 标签只替换 src 更稳
        img["src"] = paths[0]
        if len(paths) > 1:
            # PDF 多页:在第一张后追加后续图片标签
            container = img.parent or soup
            for p in paths[1:]:
                extra = soup.new_tag("img", src=p)
                img.append(extra)  # type: ignore[arg-type]
                img = extra
        changed = True

    return str(soup) if changed else html


def _dir_size(path: Path) -> int:
    """目录总字节数（一层文件即可，缓存目录结构扁平；出错按 0 计）。"""
    total = 0
    try:
        for child in path.iterdir():
            try:
                if child.is_file():
                    total += child.stat().st_size
                elif child.is_dir():
                    total += _dir_size(child)
            except OSError:
                continue
    except OSError:
        pass
    return total


# ---------- 导出上下文 ----------

class MaterialContext:
    """单次导出的材料解析上下文：去重、缓存、清理、报告。"""

    def __init__(self, tmp_root: Optional[str] = None, ttl_hours: int = CACHE_TTL_HOURS):
        self.tmp_root = Path(tmp_root) if tmp_root else (_media_root() / "tmp_bid_images")
        self.ttl_hours = ttl_hours
        # url -> 本地绝对路径元组（单次导出内去重；预解析与渲染共用）
        self.resolved: dict = {}
        # url -> 失败原因（同一 URL 多处引用只实际解析一次）
        self.failed: dict = {}
        # 已记入 ok 报告的 url（预解析命中后由渲染阶段补记，防止重复/空归属）
        self.ok_urls: set = set()
        # PDF 材料链接反查结果记忆（<a>/<embed> 逐个反查要查库）
        self.pdf_ref_cache: dict = {}
        # 本次导出真实创建的临时目录（仅 dl_* 下载目录），cleanup 只删这些；
        # 内容缓存目录跨导出保留，由 cleanup_stale 按 TTL/容量淘汰
        self.created_dirs: set = set()
        self.ok: list = []
        self.missing: list = []
        self._dl_dir: Optional[Path] = None

    def download_dir(self) -> Path:
        """本次导出的下载目录（导出结束随 cleanup 删除）。"""
        if self._dl_dir is None:
            self._dl_dir = self.tmp_root / f"dl_{uuid.uuid4().hex[:8]}"
            self._dl_dir.mkdir(parents=True, exist_ok=True)
            self.created_dirs.add(self._dl_dir)
        return self._dl_dir

    def cleanup_stale(self, ttl_hours: Optional[int] = None) -> None:
        """导出开始时调用：清理 tmp_bid_images/ 下的过期残留与超容量缓存。

        - TTL：目录 mtime 超过 TTL 的删除（兜底崩溃残留的 dl_* 目录等）
        - 容量：内容缓存总大小超过 CACHE_MAX_TOTAL_BYTES 时按 mtime 从最旧淘汰，
          最近一小时内有写入的目录跳过（可能正被并发导出使用）
        """
        ttl = ttl_hours or self.ttl_hours
        cutoff = time.time() - ttl * 3600
        if not self.tmp_root.exists():
            return
        survivors = []
        total = 0
        for child in self.tmp_root.iterdir():
            if not child.is_dir():
                continue
            stat = child.stat()
            if stat.st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
                logger.warning("清理过期临时缓存: %s", child)
                continue
            size = _dir_size(child)
            total += size
            survivors.append((stat.st_mtime, size, child))
        if total > CACHE_MAX_TOTAL_BYTES:
            now = time.time()
            for mtime, size, child in sorted(survivors):
                if total <= CACHE_MAX_TOTAL_BYTES:
                    break
                if now - mtime < _CACHE_ACTIVE_SECS:
                    continue
                shutil.rmtree(child, ignore_errors=True)
                total -= size
                logger.warning("内容缓存超容量上限，淘汰: %s (释放 %.1fMB)", child, size / 1e6)

    def cleanup(self) -> None:
        """导出结束 finally 调用：删除本次创建的临时下载目录（用完即删）。

        内容缓存目录（PDF 页图/下载图片，按内容键命名）**保留**，供重复导出
        直接命中，不再重新下载/转图；由 cleanup_stale 按 TTL/容量统一淘汰。
        """
        for d in list(self.created_dirs):
            shutil.rmtree(d, ignore_errors=True)
        self.created_dirs.clear()
        self._dl_dir = None

    def summary(self) -> str:
        return f"OK={len(self.ok)} FAIL={len(self.missing)}"

    def write_report(self, base_dir: str, task_name: str = "") -> str:
        """生成材料清单报告文件，返回路径；写盘失败仅告警不阻断导出。"""
        try:
            lines = [
                "# 材料清单报告",
                f"- 任务: {task_name}",
                f"- 导出时间: {datetime.now():%Y-%m-%d %H:%M:%S}",
                f"- 汇总: {self.summary()}",
                "",
                "## 成功材料",
                "",
            ]
            for e in self.ok:
                lines.append(f"- `{e.url}` [{e.node}] OK ({e.kind}, {e.pages}页)")
            lines += ["", "## 缺失材料", ""]
            for m in self.missing:
                lines.append(f"- `{m.url}` {m.alt!r} [{m.node}] FAIL: {m.reason}")
            now = datetime.now().strftime("%Y%m%d%H%M%S")
            path = os.path.join(base_dir, f"{now}_material_report.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            return path
        except Exception:
            logger.exception("写入材料报告失败")
            return ""
