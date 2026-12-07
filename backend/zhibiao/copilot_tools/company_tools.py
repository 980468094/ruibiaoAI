"""公司基本信息查询工具"""
import logging
from copilot.tools import ToolResult
from credit_library.models import CreditLibrary, CompanyInfo
from .base import get_file_url

logger = logging.getLogger(__name__)



def _do_query(company_id: int, include_files: bool = True) -> ToolResult:
    """同步查询逻辑（Django ORM 只能在同步上下文运行）

    include_files=False 时不渲染「营业执照」图片行：同章已注入 [[Mn]] 占位清单时，
    system prompt 明令"严禁输出任何 http/https 图片链接"，真实预签名 URL（7 天后
    失效）与该指令直接冲突，模型照抄即产出死链。默认 True 保持工具层既有行为不变。
    """
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    company = CompanyInfo.objects.filter(library=library).first()
    if not company:
        return ToolResult(
            text_result_for_llm="该资信库下未找到公司基本信息",
            result_type="failure",
        )
    parts = [
        f"- 公司名称: {company.company_name or ''}",
        f"- 法定代表人: {company.legal_person or ''}",
        f"- 统一社会信用代码: {company.unified_social_credit_code or ''}",
        f"- 注册资本(万元): {company.registered_capital_10k or ''}",
        f"- 企业住所: {company.company_address or ''}",
        f"- 企业类型: {company.get_enterprise_type_display() if hasattr(company, 'get_enterprise_type_display') else (company.enterprise_type or '')}",
        f"- 成立日期: {company.established_at}",
        f"- 营业期限: {company.business_term_start or ''} 至 {company.business_term_end or ''}",
        f"- 经营范围: {(company.business_scope or '')[:300]}",
    ]
    if include_files:
        url = get_file_url(company.file_list)
        if url:
            parts.append(f"- 营业执照: ![]( {url} )")
    return ToolResult(text_result_for_llm="\n".join(parts), result_type="success")


def query_company_basic_text(company_id: int, include_files: bool = True) -> str:
    """同步直查企业基本信息文本（供两阶段写作阶段1 材料组装直调，不经 copilot 工具层）。"""
    result = _do_query(company_id, include_files=include_files)
    return getattr(result, "text_result_for_llm", "") or ""


def query_company_basic_section(company_id: int | None, include_files: bool = True) -> str:
    """企业基本信息 prompt 段（商务标/技术标阶段1 共用口径）。

    公司名/法人/注册资本/住所/经营范围这类"常识级"硬事实是任何章节都可能用到的
    基础知识，不依赖章节类型路由，全章节无条件注入（成本仅几百字符）。
    无 company_id、无数据或查询异常时返回空串（fail-open，不阻断写作）。

    include_files 语义见 _do_query：同章已有 [[Mn]] 占位清单时传 False，
    文本段只保留硬事实，不带营业执照图片的真实 URL。
    """
    if not company_id:
        return ""
    try:
        text = query_company_basic_text(company_id, include_files=include_files)
    except Exception:
        logger.warning(f"[company_tools] 企业基本信息查询失败，跳过注入: {company_id}")
        return ""
    if not text or "未找到" in text:
        return ""
    return "## 企业基本信息(资信库查询结果,可直接采用)\n" + text
