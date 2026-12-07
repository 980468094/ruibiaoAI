"""
招标文件解析结果查询工具

让商务标/技术标智能体按需查询 TaskBidAnaly 解析结果（项目概况、资格要求、废标条款等），
避免把所有背景信息一次性塞进 prompt 造成污染。工具通过 create_analysis_tool(task_id) 创建，
按任务绑定。

可查询的解析项名称（来自解析引擎 TaskBidAnaly.analy_name）：
项目执行摘要、基本信息解析、评标办法合同条款、资格要求、无效项及废标项、
报价要求、技术要求、技术投标文件格式、商务投标文件格式
"""
import logging

from asgiref.sync import sync_to_async
from pydantic import BaseModel, Field
from django.db import close_old_connections

from copilot.tools import Tool, ToolResult, define_tool

logger = logging.getLogger(__name__)


class QueryBidAnalysisParams(BaseModel):
    analy_names: list[str] = Field(
        description=(
            "要查询的解析项名称列表，如['基本信息解析']。可选项："
            "项目执行摘要、基本信息解析、评标办法合同条款、资格要求、"
            "无效项及废标项、报价要求、技术要求、技术投标文件格式、商务投标文件格式"
        )
    )


def query_analysis_text(task_id: int, analy_names: list[str] | None = None) -> str:
    """查询 TaskBidAnaly 解析结果并格式化为文本（每项最多 6000 字符，超出截断）。

    供正文阶段 L1 预取直接调用（非工具路径）。未找到任何解析项返回空字符串。
    """
    close_old_connections()
    from zhibiao.models import TaskBidAnaly

    query = TaskBidAnaly.objects.filter(task_id=task_id)
    names = [n for n in (analy_names or []) if n and str(n).strip()]
    if names:
        query = query.filter(analy_name__in=names)
    rows = list(query.order_by("id"))
    parts = []
    for r in rows:
        result_text = r.result or ""
        if len(result_text) > 6000:
            result_text = result_text[:6000] + "\n...[内容过长已截断]"
        parts.append(f"【{r.analy_name}】\n{result_text}")
    return "\n\n".join(parts)


def _do_query(task_id, analy_names) -> ToolResult:
    # sync_to_async 线程的 MySQL 连接可能陈旧超时，先清理避免 "Server has gone away"
    close_old_connections()
    try:
        text = query_analysis_text(task_id, analy_names)
        names = [n for n in (analy_names or []) if n and str(n).strip()]
        if not text:
            return ToolResult(
                text_result_for_llm=f"未找到解析项：{names or '全部'}",
                result_type="success",
            )
        return ToolResult(text_result_for_llm=text, result_type="success")
    except Exception as e:
        logger.error(f"[query_bid_analysis] 查询解析结果失败: {e}", exc_info=True)
        return ToolResult(text_result_for_llm=f"查询解析结果失败: {str(e)}", result_type="failure")


def create_analysis_tool(task_id) -> Tool:
    """创建绑定到指定任务的解析结果查询工具"""

    @define_tool(
        description=(
            "查询招标文件的解析结果（背景信息），按解析项名称按需获取，如项目概况、资格要求、"
            "废标条款、报价要求等。编写章节前如需了解招标文件背景，调用此工具查询对应解析项；"
            "不要一次性查询所有解析项"
        ),
        skip_permission=True,
        defer="never",
    )
    async def query_bid_analysis(params: QueryBidAnalysisParams) -> ToolResult:
        return await sync_to_async(_do_query)(task_id, params.analy_names)

    return query_bid_analysis
