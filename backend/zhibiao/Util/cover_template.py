"""封面/标题页固定模板渲染器。

放弃"让 LLM 排版封面"的路线(模型不可靠,持续无视样式指令);
改为 slate/成熟 SaaS 的标准做法: 固定模板 + 槽位填充。

- 模板 HTML 内置 Word 版式(居中/字号/间距),不依赖模型输出
- 槽位值从资信库确定性提取(公司名称/法人/统一社会信用代码等)
- 未绑定资信库时降级为 [待填写]
- 渲染结果不含任何元话语/说明块
"""
from typing import Optional

from django.apps import apps

# ── 封面 HTML 模板(内联 style 模拟 Word 版式) ──
_COVER_TEMPLATE = """<p style="text-align:right; font-size:16px; color:#333;">{label}</p>
<p style="height:120px;"></p>
<p style="text-align:center; font-size:20px; color:#555;">{project_name}</p>
<p style="text-align:center; font-size:32px; font-weight:bold; letter-spacing:8px; margin-top:40px;">投 标 文 件</p>
<p style="text-align:center; font-size:18px; color:#555; margin-top:16px;">（{bid_type}）</p>
<p style="height:160px;"></p>
<p style="text-align:right; font-size:16px; margin-right:60px; line-height:2.2;">招标人：{tenderer}</p>
<p style="text-align:right; font-size:16px; margin-right:60px; line-height:2.2;">投标人（盖章）：{company_name}</p>
<p style="text-align:right; font-size:16px; margin-right:60px; line-height:2.2;">法定代表人或其委托代理人（签字或盖章）：{legal_person}</p>
<p style="text-align:right; font-size:16px; margin-right:60px; line-height:2.2;">日期：{date}</p>"""


def parse_slot_values(task) -> dict:
    """从 task 绑定的资信库提取封面槽位值。未绑定则返回空 dict。"""
    slots = {
        "company_name": "",
        "legal_person": "",
        "uscc": "",
        "tenderer": "",
    }
    company = _get_company(task)
    if company:
        slots["company_name"] = (company.company_name or "").strip()
        slots["legal_person"] = (company.legal_person or "").strip()
        slots["uscc"] = (company.unified_social_credit_code or "").strip()
    return slots


def render_cover_html(
    task,
    project_name: str = "",
    label: str = "副本",
    bid_type: str = "商务技术标",
    date: str = "",
) -> str:
    """渲染封面 HTML。槽位值优先用传入参数,缺失时从资信库提取。"""
    slots = parse_slot_values(task)
    return _COVER_TEMPLATE.format(
        label=_esc(label or "副本"),
        project_name=_esc(project_name or "（项目名称）"),
        bid_type=_esc(bid_type or "商务技术标"),
        tenderer=_esc(slots["tenderer"] or "[招标人]"),
        company_name=_esc(slots["company_name"] or "[待填写]"),
        legal_person=_esc(slots["legal_person"] or "[待填写]"),
        date=_esc(date or "     年   月   日"),
    )


def _esc(text: str) -> str:
    """HTML 转义。"""
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _get_company(task):
    """从 task.company_id 取资信库对应的 CompanyInfo。"""
    if not task or not getattr(task, "company_id", None):
        return None
    CompanyInfo = apps.get_model("credit_library", "CompanyInfo")
    return CompanyInfo.objects.filter(library_id=task.company_id).first()
