"""统一的文档→Markdown 解析服务。

此前 pdf/docx/doc 在各模块各走一套转换：招标解析用 markitdown（有损）、
知识库用 Docx2txtLoader（纯文本，标题/表格结构全丢）、商务标模板用
mammoth→HTML。这里收敛为单一约定：

- .doc 统一先经 LibreOffice 转 .docx（doctodocx，全局信号量限流）；
- .docx 统一走 mammoth→语义 HTML→Markdown（pandoc gfm，缺 pandoc 时退化
  markdownify），转换前经 docx_repair 规范化平台导出的异常 zip 条目；
- pdf 走 MinerU 云 API（zhibiao.Util.mineru_api，由调用方按需接入进度流）。

并发约定：LibreOffice 转换由 doctodocx 的进程级信号量限流，多个上传同时
到达时排队执行；本模块自身无共享可变状态，线程安全。
"""
import logging
import os
import re
import shutil
import tempfile

logger = logging.getLogger(__name__)

# mammoth 默认把 docx 内嵌图片转成 base64 data URI 塞进 HTML，会把 md 撑爆，
# 且下游（LLM 检索/切块）不消费图片，统一剥离 <img> 标签。
_IMG_TAG_RE = re.compile(r"<img\b[^>]*/?>", re.IGNORECASE)


def ensure_docx(file_path: str) -> str:
    """任意 doc/docx 路径 → 可供 mammoth 读取的 docx 路径。

    .doc 在源文件同目录生成 <name>.docx 兄弟文件（沿用既有行为，
    调用方负责清理兄弟文件）；已在临时目录里的输入可改用
    docx_to_markdown，由其自动清理。
    """
    from application.util.doctodocx import doc_to_docx_libreoffice

    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".docx":
        return file_path
    if ext == ".doc":
        converted = doc_to_docx_libreoffice(file_path)
        if not converted:
            raise RuntimeError(f".doc 转 .docx 失败(检查 LibreOffice/soffice 是否安装): {file_path}")
        return converted
    raise ValueError(f"不支持的文件类型: {ext}")


def _drop_image(image):
    """mammoth convert_image 钩子：输出空 <img>，随后整体剥离。"""
    return {"src": ""}


def _docx_to_html(file_path: str) -> str:
    """docx→语义 HTML（保留标题/表格/加粗/下划线）。失败抛异常。"""
    import mammoth

    docx_path = ensure_docx(file_path)
    with open(docx_path, "rb") as f:
        # mammoth 默认不映射下划线(<u>)，显式 style_map 保住下划线格式
        result = mammoth.convert_to_html(f, style_map="u => u",
                                         convert_image=mammoth.images.img_element(_drop_image))
    # mammoth.messages 含转换告警(如不支持的结构)。逐条 INFO 会刷屏——一份
    # 招标文件动辄几十条未知样式告警，聚合为一条摘要，明细降级到 DEBUG。
    if result.messages:
        unique_msgs = list(dict.fromkeys(m.message for m in result.messages))
        logger.info("mammoth 转换告警 %d 条（去重 %d 种，如：%s），明细见 DEBUG 日志",
                    len(result.messages), len(unique_msgs), "；".join(unique_msgs[:3]))
        for msg in unique_msgs:
            logger.debug("mammoth 告警明细: %s", msg)
    return _IMG_TAG_RE.sub("", result.value)


def html_to_markdown(html: str) -> str:
    """HTML→Markdown。优先 pandoc(gfm：HTML 表格转管道表，利于 LLM 检索)；
    pandoc 未安装时退化 markdownify（表格保留 HTML 原样）。"""
    try:
        import pypandoc
        return pypandoc.convert_text(html, "gfm", format="html").strip()
    except OSError:
        logger.warning("pandoc 不可用，退化用 markdownify 转换 HTML→Markdown")
    from markdownify import markdownify
    return markdownify(html, heading_style="ATX", bullets="-").strip()


def docx_to_markdown(file_path: str) -> str:
    """doc/docx→Markdown，保留标题层级与表格结构。

    .doc 输入会先复制到临时目录再转换，转换产物随临时目录自动清理，
    不污染源文件所在目录。
    """
    from application.util.docx_repair import repair_docx

    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".doc":
        tmp_dir = tempfile.mkdtemp(prefix="doc2md_")
        try:
            copied = shutil.copy(file_path, os.path.join(tmp_dir, os.path.basename(file_path)))
            docx_path = ensure_docx(copied)
            return html_to_markdown(_docx_to_html(docx_path))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    if ext != ".docx":
        raise ValueError(f"docx_to_markdown 不支持的文件类型: {ext}")
    # 部分投标平台导出的 docx 条目名用反斜杠（word\document.xml），先规范化
    repair_docx(file_path)
    return html_to_markdown(_docx_to_html(file_path))
