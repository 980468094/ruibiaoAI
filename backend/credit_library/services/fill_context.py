"""合并 CompanyInfo + Staff(法定代表人) → 统一的标签填充上下文。

所有值已格式化为可直接填入模板的字符串。缺失字段不出现在 dict 中（而非填 None），
由调用方决定留空还是保留原标签。
"""
import logging
from datetime import date
from typing import Optional

from django.apps import apps

logger = logging.getLogger(__name__)


# ── 数据源查询 ──

def _get_company(task):
    """从 task.company_id 取资信库对应的 CompanyInfo。"""
    if not task or not getattr(task, "company_id", None):
        return None
    CompanyInfo = apps.get_model("credit_library", "CompanyInfo")
    return CompanyInfo.objects.filter(library_id=task.company_id).first()


def _get_legal_representative(task):
    """取资信库下 bidder_identity="3"（法人）的 Staff。"""
    if not task or not getattr(task, "company_id", None):
        return None
    Staff = apps.get_model("credit_library", "Staff")
    return Staff.objects.filter(
        library_id=task.company_id, bidder_identity="3"
    ).first()


# ── 构建上下文 ──

def build_fill_context(task) -> dict[str, str]:
    """构建标签填充上下文。返回 {ctx_key: 已格式化的字符串值}。

    数据源：
    - CompanyInfo：公司基本字段
    - Staff（bidder_identity="3"）：法定代表人的人员信息
    """
    ctx: dict[str, str] = {}

    company = _get_company(task)
    if company:
        ctx.update(_company_to_ctx(company))

    staff = _get_legal_representative(task)
    if staff:
        ctx.update(_staff_to_ctx(staff))

    return ctx


def _company_to_ctx(company) -> dict[str, str]:
    """CompanyInfo → 上下文字段。"""
    from credit_library.choices import ENTERPRISE_TYPES

    ctx: dict[str, str] = {}

    if company.company_name:
        ctx["company_name"] = company.company_name
    if company.unified_social_credit_code:
        ctx["uscc"] = company.unified_social_credit_code
    if company.legal_person:
        ctx["legal_person"] = company.legal_person
    if company.enterprise_type:
        ctx["enterprise_type"] = _choice_label(ENTERPRISE_TYPES, company.enterprise_type)
    if company.company_address:
        ctx["address"] = company.company_address
    if company.established_at:
        ctx["established_at"] = _format_date_cn(company.established_at)
    if company.business_term_start or company.business_term_end:
        ctx["business_term"] = _format_business_term(
            company.business_term_start, company.business_term_end
        )
    if company.registered_capital_10k is not None:
        ctx["registered_capital"] = f"{company.registered_capital_10k}万元"
    if company.business_scope:
        ctx["business_scope"] = company.business_scope
    if company.bank_name:
        ctx["bank_name"] = company.bank_name
    if company.bank_account:
        ctx["bank_account"] = company.bank_account
    if company.registration_authority:
        ctx["registration_authority"] = company.registration_authority
    return ctx


def _staff_to_ctx(staff) -> dict[str, str]:
    """Staff（法定代表人）→ 上下文字段。"""
    from credit_library.choices import GENDER

    ctx: dict[str, str] = {}

    if staff.name:
        ctx["staff_name"] = staff.name
    if staff.gender:
        ctx["gender"] = _choice_label(GENDER, staff.gender)
    if staff.id_number and len(staff.id_number) >= 18:
        try:
            ctx["age"] = str(_calc_age_from_id(staff.id_number))
        except (ValueError, IndexError):
            logger.debug("身份证号推算年龄失败(跳过 age 字段): id_number=%s", staff.id_number[:6])
    if staff.position:
        ctx["position"] = staff.position
    if staff.phone:
        ctx["phone"] = staff.phone
    return ctx


# ── 格式化辅助 ──

def _format_date_cn(d: date) -> str:
    """date → '2015年3月20日'。"""
    return f"{d.year}年{d.month}月{d.day}日"


def _format_business_term(start: Optional[date], end: Optional[date]) -> str:
    """营业期限格式化。end 为空或遥远的未来 → '长期'。"""
    if not start:
        return ""
    if not end or end.year >= 2099:
        return f"{_format_date_cn(start)}至长期"
    return f"{_format_date_cn(start)}至{_format_date_cn(end)}"


def _calc_age_from_id(id_number: str) -> int:
    """从 18 位身份证号计算年龄。"""
    birth_year = int(id_number[6:10])
    today = date.today()
    return today.year - birth_year


def _choice_label(choices, value) -> str:
    """从 choices 列表找对应 label，找不到返回原值。"""
    if not value:
        return ""
    for k, v in choices:
        if k == value:
            return v
    return value
