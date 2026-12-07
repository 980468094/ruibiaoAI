"""财务文件查询工具"""
import logging
from typing import Optional
from django.db.models import Q
from copilot.tools import ToolResult
from credit_library.choices import FINANCE_TYPES
from credit_library.models import CreditLibrary, FinanceFile
from .base import get_file_url, join_within_budget

logger = logging.getLogger(__name__)

_MAX_ITEMS = 50
_MAX_CHARS = 8000



def _do_query(company_id: int, file_type: Optional[str] = None, include_files: bool = True) -> ToolResult:
    """include_files=False 不渲染财务文件图片行（同章已有 [[Mn]] 占位清单时必须关闭，
    否则真实预签名 URL 与 system prompt「严禁输出任何 http/https 链接」冲突，见 performance_tools）。"""
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    query = FinanceFile.objects.filter(library=library, is_enabled=True)
    if file_type:
        # file_type 是 choices 字段，DB 存 key（实测全为 '1'）。
        # LLM 通常传中文 label（'审计报告'），必须反查回 key 再过滤，
        # 否则 file_type__icontains='审计报告' 恒命中 0 条。
        needle = file_type.strip()
        # 双向包含匹配仅在 needle 至少 2 个字符时启用：空串会让
        # '' in label 对每个 label 恒为真，单字符（如 '证'）同样会命中
        # 一大批 label，二者都把过滤退化成「全部 key 的 OR」——反而会漏掉
        # file_type 为空或不在 choices 内的行。精确 key 匹配（needle == k）
        # 始终保留，保证直接传原始 key（如 '1'）仍然可用。
        keys = [
            k for k, label in FINANCE_TYPES
            if needle == k or (
                len(needle) >= 2 and (needle in label or label in needle)
            )
        ]
        if not keys:
            # 传了类型却匹配不到任何已知 key（typo、或属于其他材料库的取值）：
            # 不能静默跳过过滤返回全部，否则调用方拿到的是「自信但范围错误」的
            # 全量数据且毫无信号。与零行路径保持同样的返回语义。
            return ToolResult(
                text_result_for_llm=f"未找到财务文件信息（类型: {file_type}）",
                result_type="success",
            )
        cond = Q()
        for k in keys:
            cond |= Q(file_type=k)
        query = query.filter(cond)
    total = query.count()
    files = list(query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not files:
        type_hint = f"（类型: {file_type}）" if file_type else ""
        return ToolResult(
            text_result_for_llm=f"未找到财务文件信息{type_hint}",
            result_type="success",
        )
    parts = []
    for fin in files:
        part = [
            f"【{fin.file_name}】",
            f"  - 文件类型: {fin.get_file_type_display() if hasattr(fin, 'get_file_type_display') else (fin.file_type or '')}",
            f"  - 证书编号: {fin.certificate_no or '无'}",
            f"  - 有效期: {fin.validity_start or ''} 至 {fin.validity_end or ''}",
        ]
        if include_files:
            url = get_file_url(fin.file_list)
            if url:
                part.append(f"  - 财务文件: ![]( {url} )")
        parts.append("\n".join(part))
    return ToolResult(
        text_result_for_llm=join_within_budget(parts, total, _MAX_CHARS),
        result_type="success",
    )


def query_finance_text(company_id: int, file_type: Optional[str] = None, include_files: bool = True) -> str:
    """同步直查企业财务文件文本（供两阶段写作阶段1 材料组装直调，不经 copilot 工具层）。file_type 为空返回全部。"""
    result = _do_query(company_id, file_type, include_files=include_files)
    return getattr(result, "text_result_for_llm", "") or ""
