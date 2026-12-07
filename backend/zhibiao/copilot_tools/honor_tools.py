"""荣誉证书查询工具"""
import logging
from datetime import date
from typing import Optional
from copilot.tools import ToolResult
from credit_library.models import CreditLibrary, HonorCertificate
from .base import get_file_url, join_within_budget

logger = logging.getLogger(__name__)

_MAX_ITEMS = 50
_MAX_CHARS = 8000



def _do_query(company_id: int, h_type: Optional[str] = None, include_files: bool = True) -> ToolResult:
    """include_files=False 不渲染荣誉证书图片行（同章已有 [[Mn]] 占位清单时必须关闭，
    否则真实预签名 URL 与 system prompt「严禁输出任何 http/https 链接」冲突，见 performance_tools）。"""
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    query = HonorCertificate.objects.filter(library=library, is_enabled=True)
    if h_type:
        query = query.filter(h_type__icontains=h_type)
    total = query.count()
    honors = list(query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not honors:
        type_hint = f"（类型: {h_type}）" if h_type else ""
        return ToolResult(
            text_result_for_llm=f"未找到荣誉证书信息{type_hint}",
            result_type="success",
        )
    parts = []
    for honor in honors:
        part = [
            f"【{honor.name}】",
            f"  - 荣誉类型: {honor.h_type or ''}",
            f"  - 证书编号: {honor.number or ''}",
            f"  - 有效期: {honor.valid_from} 至 {honor.valid_to}",
            f"  - 状态: {'有效' if honor.valid_to and honor.valid_to >= date.today() else '过期'}",
        ]
        if include_files:
            url = get_file_url(honor.file_list)
            if url:
                part.append(f"  - 荣誉证书: ![]( {url} )")
        parts.append("\n".join(part))
    return ToolResult(
        text_result_for_llm=join_within_budget(parts, total, _MAX_CHARS),
        result_type="success",
    )


def query_honors_text(company_id: int, h_type: Optional[str] = None, include_files: bool = True) -> str:
    """同步直查企业荣誉证书文本（供两阶段写作阶段1 材料组装直调，不经 copilot 工具层）。h_type 为空返回全部。"""
    result = _do_query(company_id, h_type, include_files=include_files)
    return getattr(result, "text_result_for_llm", "") or ""
