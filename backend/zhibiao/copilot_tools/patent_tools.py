"""专利查询工具"""
import logging
from datetime import date
from typing import Optional
from copilot.tools import ToolResult
from credit_library.models import CreditLibrary, Patent
from .base import get_file_url, join_within_budget

logger = logging.getLogger(__name__)

_MAX_ITEMS = 50
_MAX_CHARS = 8000



def _do_query(company_id: int, cert_type: Optional[str] = None, include_files: bool = True) -> ToolResult:
    """include_files=False 不渲染专利证书图片行（同章已有 [[Mn]] 占位清单时必须关闭，
    否则真实预签名 URL 与 system prompt「严禁输出任何 http/https 链接」冲突，见 performance_tools）。"""
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    query = Patent.objects.filter(library=library, is_enabled=True)
    if cert_type:
        query = query.filter(certificate_type__icontains=cert_type)
    total = query.count()
    patents = list(query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not patents:
        type_hint = f"（类型: {cert_type}）" if cert_type else ""
        return ToolResult(
            text_result_for_llm=f"未找到专利信息{type_hint}",
            result_type="success",
        )
    parts = []
    for patent in patents:
        part = [
            f"【{patent.name}】",
            f"  - 专利号: {patent.patent_no or ''}",
            f"  - 证书类型: {patent.certificate_type or ''}",
            f"  - 有效期: {patent.valid_from} 至 {patent.valid_to}",
            f"  - 状态: {'有效' if patent.valid_to and patent.valid_to >= date.today() else '过期'}",
        ]
        if include_files:
            url = get_file_url(patent.file_list)
            if url:
                part.append(f"  - 专利证书: ![]( {url} )")
        parts.append("\n".join(part))
    return ToolResult(
        text_result_for_llm=join_within_budget(parts, total, _MAX_CHARS),
        result_type="success",
    )


def query_patents_text(company_id: int, cert_type: Optional[str] = None, include_files: bool = True) -> str:
    """同步直查企业专利文本（供两阶段写作阶段1 材料组装直调，不经 copilot 工具层）。cert_type 为空返回全部。"""
    result = _do_query(company_id, cert_type, include_files=include_files)
    return getattr(result, "text_result_for_llm", "") or ""
