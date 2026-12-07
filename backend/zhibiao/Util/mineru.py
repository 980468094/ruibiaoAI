"""PDF 解析入口。

本模块只负责把 PDF 交给 MinerU 精准解析云 API 并返回 Markdown 文本。
本地 MinerU 管线（pipeline / vlm）及随之引入的 MinerU 源码已移除——
生产调用方（``zhibiao.views.analy_bid``、``knowledge_base.tasks``）均使用
``backend="api"``，云 API 客户端见 :mod:`zhibiao.Util.mineru_api`。
"""
from typing import Callable, Optional


def parse_doc(
    pdf_file: str,
    output_dir: Optional[str] = None,
    backend: str = "api",
    parse_method: str = "auto",
    formula_enable: bool = True,
    table_enable: bool = True,
    p_lang: str = "ch",
    server_url: Optional[str] = None,
    on_progress: Optional[Callable] = None,
) -> str:
    """解析 PDF 并返回 Markdown 文本。

    Args:
        pdf_file: 本地 PDF 路径。
        output_dir: 兼容旧调用保留；云 API 模式不使用。
        backend: 仅支持 ``"api"``（MinerU 精准解析云 API）。
        parse_method: 兼容旧调用保留。
        formula_enable: 是否启用公式识别。
        table_enable: 是否启用表格识别。
        p_lang: 文档语言。
        server_url: 兼容旧调用保留。
        on_progress: 进度回调 ``(event_type: str, data: dict)``。

    Raises:
        ValueError: 传入不受支持的本地解析后端时。
    """
    if backend != "api":
        raise ValueError(
            f"不支持的解析后端: {backend!r}；仅支持 MinerU 云 API（backend='api'）"
        )

    from zhibiao.Util.mineru_api import parse_pdf_via_api

    return parse_pdf_via_api(
        pdf_path=pdf_file,
        language=p_lang,
        enable_table=table_enable,
        enable_formula=formula_enable,
        on_progress=on_progress,
    )
