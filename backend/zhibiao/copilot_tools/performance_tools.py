"""业绩查询工具"""
import logging
from copilot.tools import ToolResult
from credit_library.models import CreditLibrary, Performance
from .base import get_file_url, join_within_budget

logger = logging.getLogger(__name__)

_MAX_ITEMS = 50
_MAX_CHARS = 8000



def _do_query(company_id: int, include_files: bool = True) -> ToolResult:
    """查询企业业绩并渲染为 prompt 文本。

    include_files=False 时不渲染「业绩证明」图片行——当同章已注入 [[Mn]]
    占位清单时必须关闭：system prompt 会明令"严禁输出任何 http/https 图片
    链接"，此时文本段里的真实预签名 URL（7 天后失效）与该指令直接冲突，
    模型照抄就会产出死链。默认 True 保持工具层既有行为不变。
    """
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    perf_query = Performance.objects.filter(library=library, is_enabled=True)
    total = perf_query.count()
    perfs = list(perf_query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not perfs:
        return ToolResult(
            text_result_for_llm="未找到业绩信息",
            result_type="success",
        )
    parts = []
    for perf in perfs:
        part = [
            f"【{perf.contract_name}】",
            f"  - 甲方: {perf.party_a_name or ''}",
            f"  - 项目地点: {perf.project_location or '无'}",
            f"  - 合同金额(万元): {perf.contract_amount_10k}",
            f"  - 签订日期: {perf.sign_date or '无'}",
            f"  - 项目状态: {perf.get_project_status_display() if hasattr(perf, 'get_project_status_display') else (perf.project_status or '')}",
        ]
        if include_files:
            url = get_file_url(perf.file_list)
            if url:
                part.append(f"  - 业绩证明: ![]( {url} )")
        parts.append("\n".join(part))
    return ToolResult(
        text_result_for_llm=join_within_budget(parts, total, _MAX_CHARS),
        result_type="success",
    )


def query_performance_text(company_id: int, include_files: bool = True) -> str:
    """同步直查企业业绩文本（供两阶段写作阶段1 材料组装直调，不经 copilot 工具层）。

    include_files 语义见 _do_query：同章已有 [[Mn]] 占位清单时传 False，
    文本段只保留硬事实（甲方/金额/签订日期/项目状态），不带任何 URL。
    """
    result = _do_query(company_id, include_files=include_files)
    return getattr(result, "text_result_for_llm", "") or ""
