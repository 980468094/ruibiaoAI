"""其他材料查询工具（材料库第 8 类，原先无任何查询入口）。"""
import logging
from typing import Optional

from copilot.tools import ToolResult

from credit_library.models import CreditLibrary, OtherMaterial
from .base import get_file_url, join_within_budget

logger = logging.getLogger(__name__)

_MAX_ITEMS = 50
_MAX_CHARS = 8000



def _do_query(company_id: int, o_type: Optional[str] = None) -> ToolResult:
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    query = OtherMaterial.objects.filter(library=library, is_enabled=True)
    if o_type:
        query = query.filter(o_type__icontains=o_type)
    total = query.count()
    materials = list(query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not materials:
        type_hint = f"（类型: {o_type}）" if o_type else ""
        return ToolResult(
            text_result_for_llm=f"未找到其他材料信息{type_hint}",
            result_type="success",
        )
    parts = []
    for m in materials:
        part = [
            f"【{m.title}】",
            f"  - 类型: {m.o_type or ''}",
            f"  - 编号: {m.number or ''}",
            f"  - 有效期: {m.valid_from} 至 {m.valid_to}",
        ]
        if m.content:
            part.append(f"  - 内容: {m.content[:200]}")
        url = get_file_url(m.file_list)
        if url:
            part.append(f"  - 材料文件: ![]( {url} )")
        parts.append("\n".join(part))
    return ToolResult(
        text_result_for_llm=join_within_budget(parts, total, _MAX_CHARS),
        result_type="success",
    )


def query_other_materials_text(company_id: int, o_type: Optional[str] = None) -> str:
    """同步直查其他材料文本（供阶段1 材料组装直调，不经 copilot 工具层）。"""
    result = _do_query(company_id, o_type)
    return getattr(result, "text_result_for_llm", "") or ""

