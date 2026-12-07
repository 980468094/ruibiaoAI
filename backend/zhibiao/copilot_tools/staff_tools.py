"""人员信息查询工具"""
import logging
from typing import Optional
from copilot.tools import ToolResult
from django.db import close_old_connections
from django.db.models import Q
from credit_library.models import CreditLibrary, Staff
from .base import get_file_url, join_within_budget, mask_id_number

logger = logging.getLogger(__name__)

_MAX_ITEMS = 50
_MAX_CHARS = 8000



def _do_query(company_id: int, positions: Optional[str] = None, include_files: bool = True) -> ToolResult:
    """include_files=False 不渲染身份证/社保/人员证书图片行（同章已有 [[Mn]] 占位清单时
    必须关闭，否则真实预签名 URL 与 system prompt「严禁输出任何 http/https 链接」冲突，
    见 performance_tools）。身份证号脱敏等事实字段不受影响。"""
    # sync_to_async 线程的 MySQL 连接可能陈旧超时，先清理避免 "Server has gone away"
    close_old_connections()
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    staff_query = Staff.objects.filter(library=library, is_enabled=True)
    if positions:
        q_filter = Q()
        for pos in positions.split(","):
            pos = pos.strip()
            if pos:
                q_filter |= Q(position__icontains=pos)
        staff_query = staff_query.filter(q_filter)
    total = staff_query.count()
    staff_list = list(staff_query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not staff_list:
        pos_hint = f"（职位: {positions}）" if positions else ""
        return ToolResult(
            text_result_for_llm=f"未找到人员信息{pos_hint}",
            result_type="success",
        )
    identity_map = {"1": "员工", "2": "授权代表", "3": "法人"}
    parts = []
    for s in staff_list:
        identity = identity_map.get(str(s.bidder_identity), "员工")
        gender = "女" if s.gender == "0" else "男" if s.gender == "1" else s.gender
        # 身份证号脱敏后再渲染：本工具的 text_result_for_llm 会直接回传给模型，
        # 而模型（外部 LLM）不需要号码原文——授权委托书/身份证明模板引用的是
        # 下方随附的身份证正反面扫描件链接，不是这段数字（见 base.mask_id_number）。
        id_number = mask_id_number(s.id_number)
        part = [
            f"【{s.name}】",
            f"  - 性别: {gender}",
            f"  - 职位: {s.position or ''}",
            f"  - 职称: {s.title or '无'}",
            f"  - 投标人身份: {identity}",
            f"  - 身份证号: {id_number}",
        ]
        front_url = get_file_url(s.id_card_front) if include_files else ""
        back_url = get_file_url(s.id_card_back) if include_files else ""
        if front_url:
            part.append(f"  - 身份证正面: ![]( {front_url} )")
        if back_url:
            part.append(f"  - 身份证反面: ![]( {back_url} )")
        social_url = get_file_url(s.social_security_file) if include_files else ""
        if social_url:
            part.append(f"  - 社保证明: ![]( {social_url} )")
        certs = s.certificates.filter(is_enabled=True)
        for cert in certs:
            cert_name = cert.name or cert.certificate_type or "执业证书"
            cert_url = get_file_url(cert.file_list) if include_files else ""
            if cert_url:
                part.append(f"  - {cert_name}: ![]( {cert_url} )")
        parts.append("\n".join(part))
    return ToolResult(
        text_result_for_llm=join_within_budget(parts, total, _MAX_CHARS),
        result_type="success",
    )


def query_staff_text(company_id: int, positions: Optional[str] = None, include_files: bool = True) -> str:
    """同步直查企业人员信息文本（供两阶段写作的阶段1材料组装直调，不经 copilot 工具层）。"""
    result = _do_query(company_id, positions, include_files=include_files)
    return getattr(result, "text_result_for_llm", "") or ""
