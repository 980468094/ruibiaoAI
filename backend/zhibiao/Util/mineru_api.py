"""
MinerU 精准解析云 API 客户端（https://mineru.net）。

通过 MinerU 精准解析服务解析本地 PDF，返回 Markdown 文本。
流程：批量申请签名上传 URL → PUT 上传文件 → 批量轮询直到完成 → 下载 zip → 解压取 markdown。

精准解析 API 特性：
- 需 Bearer Token 鉴权
- 单文件 ≤ 200MB、≤ 200 页
- 输出 zip 包，含 markdown / json / docx / html / latex
- 支持 pipeline / vlm / MinerU-HTML 三种模型
"""
import os
import shutil
import time
import zipfile
from io import BytesIO

import requests
from loguru import logger

from application.settings import MINERU_API_BASE, MINERU_DEFAULT_LANGUAGE, MINERU_API_TOKEN


class MineruApiException(Exception):
    """MinerU 云 API 调用异常（申请链接/上传/解析失败、超时）。"""


def _auth_header() -> dict:
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {MINERU_API_TOKEN}",
    }


def _request_with_retry(fn, *, retries: int = 2, retry_interval: float = 2, desc: str = ""):
    """网络层轻量重试：连接失败/超时/5xx 时退避重试。

    用于轮询查询、结果下载这类单次请求——一次网络抖动不应触发整批重跑
    （整批重跑意味着重新上传大文件，代价远高于原地多试两次）。4xx 属
    确定性故障（鉴权/参数错误），重试无意义，直接抛出。
    """
    attempt = 0
    while True:
        try:
            return fn()
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            attempt += 1
            if attempt > retries:
                raise
            logger.warning(f"[MinerU API] {desc} 网络异常，第 {attempt}/{retries} 次重试: {e}")
            time.sleep(retry_interval * attempt)
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else None
            if status is not None and status < 500:
                raise
            attempt += 1
            if attempt > retries:
                raise
            logger.warning(f"[MinerU API] {desc} HTTP {status}，第 {attempt}/{retries} 次重试")
            time.sleep(retry_interval * attempt)


def _page_range_desc(batch_context: dict | None) -> str | None:
    """返回进度展示用的页码范围描述，如 "第 1-42 页"；无页码信息时返回 None。

    单批解析（显式 page_range / PDF 页数 ≤ 单批上限）以前不传 batch_context，
    导致进度消息显示 "第 ?-? 页"。调用方据此在无页码信息时省略页码范围。
    """
    page_start = (batch_context or {}).get("page_start")
    page_end = (batch_context or {}).get("page_end")
    if page_start is None or page_end is None:
        return None
    if page_start == page_end:
        return f"第 {page_start} 页"
    return f"第 {page_start}-{page_end} 页"


def _parse_page_range_first(page_range: str | None) -> tuple[int | None, int | None]:
    """从 page_range 字符串解析第一段的首尾页（仅用于进度展示）。

    page_range 形如 "1-10"、"5"、"2,4-6"，取第一段；解析失败返回 (None, None)。
    """
    if not page_range:
        return None, None
    first = page_range.split(",")[0].strip()
    try:
        if "-" in first:
            start_str, _, end_str = first.partition("-")
            return int(start_str), int(end_str)
        n = int(first)
        return n, n
    except ValueError:
        return None, None


def _apply_upload_url(file_name: str, language: str, enable_table: bool, is_ocr: bool,
                      enable_formula: bool, page_range: str | None) -> tuple[str, str]:
    """批量申请签名上传 URL，返回 (batch_id, file_url)。"""
    url = f"{MINERU_API_BASE}/file-urls/batch"
    file_item = {"name": file_name}
    if page_range:
        file_item["page_ranges"] = page_range
    if is_ocr:
        file_item["is_ocr"] = is_ocr

    payload = {
        "files": [file_item],
        "model_version": "vlm",
        "enable_formula": enable_formula,
        "enable_table": enable_table,
        "language": language,
    }

    logger.info(f"[MinerU API] 申请上传链接: {file_name}")
    resp = requests.post(url, headers=_auth_header(), json=payload, timeout=30)
    resp.raise_for_status()
    result = resp.json()

    if result.get("code") != 0:
        raise MineruApiException(f"申请上传链接失败: {result.get('msg', '未知错误')} (code={result.get('code')})")

    batch_id = result["data"]["batch_id"]
    file_url = result["data"]["file_urls"][0]
    logger.info(f"[MinerU API] 拿到上传链接: batch_id={batch_id}")
    return batch_id, file_url


def _upload(file_url: str, pdf_path: str) -> None:
    """PUT 上传本地文件到签名 OSS URL。"""
    logger.info(f"[MinerU API] 上传文件: {pdf_path}")
    with open(pdf_path, "rb") as f:
        put_resp = requests.put(file_url, data=f, timeout=120)
    if put_resp.status_code not in (200, 201):
        raise MineruApiException(f"文件上传失败: HTTP {put_resp.status_code}")
    logger.info("[MinerU API] 文件上传成功")


def _poll(batch_id: str, timeout: int, interval: int,
           on_progress: callable = None, batch_context: dict | None = None,
           assets_dir: str | None = None, assets_link_prefix: str | None = None) -> str:
    """批量轮询任务状态，完成后下载 zip 并解压返回 markdown 文本。

    Args:
        batch_id: 任务批次 id。
        timeout: 轮询超时秒数。
        interval: 轮询间隔秒数。
        on_progress: 进度回调，签名 on_progress(event_type, data)。
        batch_context: 批次上下文信息，随进度事件一起透传给回调。
    """
    url = f"{MINERU_API_BASE}/extract-results/batch/{batch_id}"
    state_labels = {
        "pending": "排队中",
        "running": "解析中",
        "waiting-file": "等待文件上传",
        "uploading": "文件下载中",
    }
    start = time.time()
    while time.time() - start < timeout:
        elapsed = int(time.time() - start)

        def _get_status():
            resp = requests.get(url, headers=_auth_header(), timeout=30)
            resp.raise_for_status()
            return resp.json()

        result = _request_with_retry(_get_status, desc="查询任务状态")

        if result.get("code") != 0:
            raise MineruApiException(f"查询任务失败: {result.get('msg', '未知错误')}")

        extract_results = result["data"].get("extract_result", [])
        if not extract_results:
            logger.info(f"[MinerU API] [{elapsed}s] 等待结果...")
            time.sleep(interval)
            continue

        item = extract_results[0]
        state = item.get("state")

        if state == "done":
            zip_url = item["full_zip_url"]
            logger.info(f"[MinerU API] [{elapsed}s] 解析完成，下载结果")
            if on_progress:
                page_desc = _page_range_desc(batch_context)
                on_progress("pdf_convert_batch_done", {
                    **(batch_context or {}),
                    "message": f"{page_desc}解析完成" if page_desc else "解析完成",
                })
            return _download_and_extract_markdown(zip_url, assets_dir, assets_link_prefix)

        if state == "failed":
            err_msg = item.get("err_msg", "未知错误")
            raise MineruApiException(f"解析失败: {err_msg}")

        progress = item.get("extract_progress")
        if progress:
            extracted = progress.get("extracted_pages", 0)
            total_in_batch = progress.get("total_pages", 0)
            logger.info(f"[MinerU API] [{elapsed}s] {state_labels.get(state, state)} ({extracted}/{total_in_batch})")
            if on_progress:
                page_desc = _page_range_desc(batch_context)
                on_progress("pdf_convert_progress", {
                    **(batch_context or {}),
                    "extracted_pages": extracted,
                    "total_pages_in_batch": total_in_batch,
                    "message": f"正在解析{page_desc} ({extracted}/{total_in_batch})" if page_desc else f"正在解析 ({extracted}/{total_in_batch})",
                })
        else:
            logger.info(f"[MinerU API] [{elapsed}s] {state_labels.get(state, state)}...")
        time.sleep(interval)

    raise MineruApiException(f"轮询超时 ({timeout}s)，可稍后手动查询 batch_id: {batch_id}")


def _download_and_extract_markdown(zip_url: str, assets_dir: str | None = None,
                                   assets_link_prefix: str | None = None) -> str:
    """下载结果 zip 包，解压并返回 markdown 文本。

    Args:
        zip_url: 结果 zip 包地址。
        assets_dir: 指定时把 zip 内 images/ 下的图片落盘到该目录。不指定时
            只取 md 文本，md 中的图片引用保持 MinerU 原样的相对路径（死链）。
        assets_link_prefix: 图片链接改写前缀（如 "images_42"），md 中
            `images/xxx.jpg` 会改写为 `<prefix>/xxx.jpg`，配合 assets_dir
            使用；未指定时默认取 assets_dir 的目录名。
    """

    def _download_zip():
        resp = requests.get(zip_url, timeout=120)
        resp.raise_for_status()
        return resp.content

    zip_bytes = _request_with_retry(_download_zip, desc="下载解析结果")

    with zipfile.ZipFile(BytesIO(zip_bytes)) as zf:
        # 优先取 full.md，否则找第一个 .md 文件
        md_name = "full.md"
        if md_name not in zf.namelist():
            md_files = [n for n in zf.namelist() if n.endswith(".md")]
            if not md_files:
                raise MineruApiException("结果 zip 中未找到 markdown 文件")
            md_name = md_files[0]
        with zf.open(md_name) as f:
            md_text = f.read().decode("utf-8")

        if assets_dir:
            md_text = _extract_images_and_rewrite(
                zf, md_text, assets_dir, assets_link_prefix or os.path.basename(os.path.normpath(assets_dir)))
        return md_text


def _extract_images_and_rewrite(zf, md_text: str, assets_dir: str, link_prefix: str) -> str:
    """把 zip 内 images/ 下的图片落盘到 assets_dir，并把 md 引用改写为
    `<link_prefix>/<文件名>`。MinerU 的 md 用 `images/xxx.jpg` 相对引用，
    不改写的话离开解压目录就是死链。"""
    os.makedirs(assets_dir, exist_ok=True)
    link_map = {}
    for name in zf.namelist():
        if not name.startswith("images/") or name.endswith("/"):
            continue
        file_name = os.path.basename(name)
        if not file_name:
            continue
        target = os.path.join(assets_dir, file_name)
        with zf.open(name) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        link_map[f"images/{file_name}"] = f"{link_prefix}/{file_name}"

    for old, new in link_map.items():
        md_text = md_text.replace(f"]({old})", f"]({new})")
    if link_map:
        logger.info(f"[MinerU API] 已落盘 {len(link_map)} 张结果图片到 {assets_dir}")
    return md_text


def parse_pdf_via_api(
    pdf_path: str,
    language: str = MINERU_DEFAULT_LANGUAGE,
    enable_table: bool = True,
    is_ocr: bool = False,
    enable_formula: bool = True,
    page_range: str | None = None,
    timeout: int = 300,
    interval: int = 3,
    max_pages_per_batch: int = 200,
    max_retries: int = 2,
    retry_interval: int = 5,
    on_progress: callable = None,
    assets_dir: str | None = None,
    assets_link_prefix: str | None = None,
) -> str:
    """上传本地 PDF 到 MinerU 精准解析 API，返回 markdown 文本。

    Args:
        pdf_path: 本地 PDF 文件路径。
        language: 解析语言，默认 ch。
        enable_table: 是否开启表格识别。
        is_ocr: 是否开启 OCR。
        enable_formula: 是否开启公式识别。
        page_range: 页码范围，如 "1-10" 或 "5"，逗号分隔支持 "2,4-6"。
            指定后仅解析该范围，忽略 max_pages_per_batch 自动分批。
        timeout: 单批次轮询超时秒数。
        interval: 轮询间隔秒数。
        max_pages_per_batch: 单批次最大页数，超过则自动分批解析后合并。
            仅当 page_range 未指定时生效。
        max_retries: 单批次瞬时失败最大重试次数（默认 2，即最多重试 2 次）。
            MinerU 云端偶发返回 `parsing failed, please try again later`，
            失败批次无法续跑，重试 = 重新申请上传链接整批重跑。
        retry_interval: 重试基础间隔秒数，按次数递增（第 n 次等待 n * retry_interval）。
        on_progress: 进度回调，签名 on_progress(event_type, data)。
            event_type 取值：
            - "pdf_convert_start": 开始解析，data = {total_pages, total_batches, message}
            - "pdf_convert_batch_start": 单批开始，data = {batch_index, total_batches, page_start, page_end, total_pages, message}
            - "pdf_convert_progress": 单批进度，data = {batch_index, total_batches, page_start, page_end, total_pages, extracted_pages, total_pages_in_batch, message}
            - "pdf_convert_batch_done": 单批完成，data = {batch_index, total_batches, page_start, page_end, total_pages, message}
            - "pdf_convert_done": 全部完成，data = {total_pages, total_batches, message}

    Returns:
        解析后的 markdown 文本。

        Raises:
            FileNotFoundError: 本地 PDF 不存在。
            MineruApiException: API 调用失败、解析失败或超时。

    assets_dir / assets_link_prefix: 解析结果图片落盘目录与 md 链接前缀，
        详见 _download_and_extract_markdown。
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF 文件不存在: {pdf_path}")

    # 指定了页码范围，直接单次解析
    if page_range:
        page_start, page_end = _parse_page_range_first(page_range)
        md = _parse_batch_with_retry(
            pdf_path, language, enable_table, is_ocr, enable_formula, page_range,
            timeout, interval, max_retries, retry_interval, on_progress=on_progress,
            batch_context={
                "batch_index": 1,
                "total_batches": 1,
                "page_start": page_start,
                "page_end": page_end,
                "total_pages": None,
            },
            assets_dir=assets_dir, assets_link_prefix=assets_link_prefix,
        )
        # 单批路径同样要发完成事件，否则前端会一直停留在解析进度页
        if on_progress:
            on_progress("pdf_convert_done", {
                "total_pages": None,
                "total_batches": 1,
                "message": "PDF 解析完成",
            })
        return md

    # 未指定页码范围：按 max_pages_per_batch 自动分批
    total_pages = _get_pdf_page_count(pdf_path)
    total_batches = 1
    if total_pages > max_pages_per_batch:
        total_batches = (total_pages + max_pages_per_batch - 1) // max_pages_per_batch

    if on_progress:
        on_progress("pdf_convert_start", {
            "total_pages": total_pages,
            "total_batches": total_batches,
            "message": f"PDF 共 {total_pages} 页，分 {total_batches} 批解析" if total_batches > 1 else f"PDF 共 {total_pages} 页，开始解析",
        })

    if total_pages <= max_pages_per_batch:
        md = _parse_batch_with_retry(
            pdf_path, language, enable_table, is_ocr, enable_formula, None,
            timeout, interval, max_retries, retry_interval, on_progress=on_progress,
            batch_context={
                "batch_index": 1,
                "total_batches": 1,
                "page_start": 1,
                "page_end": total_pages,
                "total_pages": total_pages,
            },
            assets_dir=assets_dir, assets_link_prefix=assets_link_prefix,
        )
        # 单批路径同样要发完成事件，否则前端会一直停留在解析进度页
        if on_progress:
            on_progress("pdf_convert_done", {
                "total_pages": total_pages,
                "total_batches": 1,
                "message": f"PDF 解析完成（共 {total_pages} 页）",
            })
        return md

    logger.info(f"[MinerU API] PDF 共 {total_pages} 页，按每批 {max_pages_per_batch} 页自动分批解析")
    md_chunks: list[str] = []
    batch_index = 0
    for start in range(1, total_pages + 1, max_pages_per_batch):
        batch_index += 1
        end = min(start + max_pages_per_batch - 1, total_pages)
        batch_range = f"{start}-{end}"
        logger.info(f"[MinerU API] 解析第 {start}-{end} 页 (共 {total_pages} 页)")
        if on_progress:
            on_progress("pdf_convert_batch_start", {
                "batch_index": batch_index,
                "total_batches": total_batches,
                "page_start": start,
                "page_end": end,
                "total_pages": total_pages,
                "message": f"正在解析第 {start}-{end} 页（第 {batch_index}/{total_batches} 批）",
            })
        chunk_md = _parse_batch_with_retry(
            pdf_path, language, enable_table, is_ocr, enable_formula, batch_range,
            timeout, interval, max_retries, retry_interval,
            on_progress=on_progress,
            batch_context={
                "batch_index": batch_index,
                "total_batches": total_batches,
                "page_start": start,
                "page_end": end,
                "total_pages": total_pages,
            },
            assets_dir=assets_dir, assets_link_prefix=assets_link_prefix,
        )
        md_chunks.append(chunk_md)

    if on_progress:
        on_progress("pdf_convert_done", {
            "total_pages": total_pages,
            "total_batches": total_batches,
            "message": f"PDF 解析完成（共 {total_pages} 页）",
        })

    return "\n\n".join(md_chunks)


def _get_pdf_page_count(pdf_path: str) -> int:
    """获取 PDF 文件总页数。"""
    import pypdfium2 as pdfium  # PDFium 绑定，宽松许可（替代 AGPL 的 PyMuPDF）
    with pdfium.PdfDocument(pdf_path) as doc:
        return len(doc)


def _parse_batch(
    pdf_path: str,
    language: str,
    enable_table: bool,
    is_ocr: bool,
    enable_formula: bool,
    page_range: str | None,
    timeout: int,
    interval: int,
    on_progress: callable = None,
    batch_context: dict | None = None,
    assets_dir: str | None = None,
    assets_link_prefix: str | None = None,
) -> str:
    """解析单批次（单次 API 调用），返回 markdown 文本。"""
    file_name = os.path.basename(pdf_path)
    batch_id, file_url = _apply_upload_url(file_name, language, enable_table, is_ocr, enable_formula, page_range)
    _upload(file_url, pdf_path)
    return _poll(batch_id, timeout, interval, on_progress=on_progress, batch_context=batch_context,
                 assets_dir=assets_dir, assets_link_prefix=assets_link_prefix)


def _is_retryable(exc: Exception) -> bool:
    """判断异常是否属可重试的瞬时故障。

    - MinerU 云端解析失败且错误文本为其官方瞬时提示
      （`parsing failed, please try again later`，官方即建议稍后重试）→ 重试；
    - 轮询超时 → 重试（云端偶发排队变慢）；
    - 网络层异常：连接失败、超时、服务端 5xx → 重试。
      4xx（如鉴权/参数错误）属确定性故障，重试无意义，不重试。
    """
    if isinstance(exc, MineruApiException):
        msg = str(exc)
        return "parsing failed, please try again later" in msg or msg.startswith("轮询超时")
    if isinstance(exc, requests.exceptions.ConnectionError):
        return True
    if isinstance(exc, requests.exceptions.Timeout):
        return True
    if isinstance(exc, requests.exceptions.HTTPError):
        return exc.response is not None and exc.response.status_code >= 500
    return False


def _parse_batch_with_retry(
    pdf_path: str,
    language: str,
    enable_table: bool,
    is_ocr: bool,
    enable_formula: bool,
    page_range: str | None,
    timeout: int,
    interval: int,
    max_retries: int,
    retry_interval: int,
    on_progress: callable = None,
    batch_context: dict | None = None,
    assets_dir: str | None = None,
    assets_link_prefix: str | None = None,
) -> str:
    """解析单批次，瞬时失败按退避重试（重试 = 重新申请上传链接整批重跑）。

    失败批次在 MinerU 云端已不可续跑，只能对「申请链接 → 上传 → 轮询」整批重来，
    因此重试包住整个 _parse_batch。进度回调在重试时会从 0 重新上报，前端属正常表现。
    """
    attempt = 0
    while True:
        try:
            return _parse_batch(
                pdf_path, language, enable_table, is_ocr, enable_formula, page_range,
                timeout, interval, on_progress=on_progress, batch_context=batch_context,
                assets_dir=assets_dir, assets_link_prefix=assets_link_prefix,
            )
        except Exception as e:
            attempt += 1
            if attempt > max_retries or not _is_retryable(e):
                raise
            pages_desc = page_range or "全部页"
            logger.warning(f"[MinerU API] 批次 {pages_desc} 第 {attempt}/{max_retries} 次重试: {e}")
            time.sleep(retry_interval * attempt)
