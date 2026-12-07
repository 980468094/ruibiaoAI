"""B档槽位填充引擎。

三类槽位：
- simple：简单槽位，从 CompanyInfo 自动填充（公司名/信用代码/法人等）
- material：材料槽位，从资信库推荐证书/业绩/人员，用户确认
- text：文本槽位，AI 生成草稿 + 手动编辑

占位符语法：
- simple：{{company_name}} {{uscc}} {{legal_person}} 等
- material：{{cert:qualification}} {{cert:performance}} {{person:staff}}

标签模式（label-based）：
- 用户按投标文件格式写"标签："（如"投 标 人："），系统自动识别并填充。
- 详见 fill_label_slots()。
"""
import re
from typing import Optional

from django.apps import apps

from credit_library.services.fill_context import build_fill_context
from credit_library.services.label_mappings import build_reverse_index

# simple 槽位：占位符名 → CompanyInfo 字段名
_SIMPLE_SLOT_MAP = {
    "company_name": "company_name",
    "uscc": "unified_social_credit_code",
    "credit_code": "unified_social_credit_code",
    "legal_person": "legal_person",
    "enterprise_type": "enterprise_type",
    "address": "company_address",
    "registered_capital": "registered_capital_10k",
    "business_scope": "business_scope",
    "bank_name": "bank_name",
    "bank_account": "bank_account",
}

_SIMPLE_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_MATERIAL_PLACEHOLDER_RE = re.compile(r"\{\{\s*(cert|person):(\w+)\s*\}\}")


def fill_simple_slots(template: str, task) -> str:
    """填充 simple 槽位。从 task 关联的资信库 CompanyInfo 取值替换 {{placeholder}}。
    无 CompanyInfo 时原样返回。"""
    company = _get_company(task)
    if not company:
        return template

    def _replace(match):
        key = match.group(1)
        field = _SIMPLE_SLOT_MAP.get(key)
        if not field:
            return match.group(0)
        val = getattr(company, field, None)
        return str(val) if val else match.group(0)

    return _SIMPLE_PLACEHOLDER_RE.sub(_replace, template)


def recommend_material_slots(task, slot_key: str, node_title: str = "") -> list:
    """材料槽位推荐：从资信库查询匹配的证书/业绩/人员。
    slot_key 形如 "cert:qualification"、"cert:performance"、"person:staff"。"""
    company = _get_company(task)
    if not company:
        return []
    library = company.library
    if not library:
        return []

    try:
        kind, _sub = slot_key.split(":", 1)
    except ValueError:
        return []

    if kind == "cert":
        return _recommend_certificates(library, node_title)
    if kind == "person":
        return _recommend_staff(library, node_title)
    return []


def _recommend_certificates(library, node_title: str) -> list:
    """推荐证书：资质，按 node_title 相关性评分排序。"""
    from datetime import date
    results = []
    Qualification = apps.get_model("credit_library", "Qualification")
    today = date.today()
    for q in Qualification.objects.filter(library=library, is_enabled=True):
        score = _relevance_score(node_title, q.name)
        # 有效期加权：有效期越长加分越多(最多 +0.3)
        if q.valid_to:
            try:
                days_left = (q.valid_to - today).days
                if days_left > 365:
                    score += 0.3
                elif days_left > 0:
                    score += 0.1
            except Exception:
                logger.debug("资质有效期加权计算失败: id=%s, valid_to=%s", q.id, q.valid_to, exc_info=True)
        results.append({
            "id": q.id, "type": "qualification", "name": q.name,
            "number": q.number, "valid_to": str(q.valid_to) if q.valid_to else "",
            "score": round(score, 3)})
    results.sort(key=lambda x: x["score"], reverse=True)
    return results


def _recommend_staff(library, node_title: str) -> list:
    """推荐人员，按 node_title 相关性评分排序。"""
    results = []
    Staff = apps.get_model("credit_library", "Staff")
    for s in Staff.objects.filter(library=library):
        score = _relevance_score(node_title, s.name + " " + (s.position or ""))
        results.append({
            "id": s.id, "type": "staff", "name": s.name,
            "position": s.position or "", "score": round(score, 3)})
    results.sort(key=lambda x: x["score"], reverse=True)
    return results


def _relevance_score(node_title: str, item_name: str) -> float:
    """计算节点标题与材料名称的相关性评分。"""
    if not node_title or not item_name:
        return 0.0
    title = node_title.lower()
    name = item_name.lower()
    score = 0.0
    # 分词(2-4 字滑动窗口)匹配
    for length in range(min(len(title), 6), 1, -1):
        for i in range(len(title) - length + 1):
            token = title[i:i + length]
            if token in name:
                score += length * 0.5  # 越长匹配权重越高
                break  # 每种长度只计一次
    return score


def _get_company(task):
    """从 task.company_id 取资信库对应的 CompanyInfo。"""
    if not task or not getattr(task, "company_id", None):
        return None
    CompanyInfo = apps.get_model("credit_library", "CompanyInfo")
    return CompanyInfo.objects.filter(library_id=task.company_id).first()


# =====================================================================
# 标签模式（label-based）填充
# =====================================================================

# 匹配行内的"标签："模式。支持全角/半角冒号、中英文混用、标签后带空格。
# group(1)=前导空白, group(2)=标签文本
_LABEL_LINE_RE = re.compile(
    r"^([\s　]*)([一-龥A-Za-z0-9]+(?:[\s　]+[一-龥A-Za-z0-9]+)*)[\s　]*[:：][\s　]*$"
)

# 行内标签+尾部占位符（如"成立时间： 年 月 日"、"投标人： （盖单位章）"）
# group(1)=前导空白, group(2)=标签文本, group(3)=冒号后的占位符文本
_INLINE_LABEL_RE = re.compile(
    r"^([\s　]*)([一-龥A-Za-z0-9]+(?:[\s　]+[一-龥A-Za-z0-9]+)*)[\s　]*[:：]"
    r"([\s　]*[（(]?[一-龥A-Za-z0-9_xX×\s]*[)）]?[\s　]*)$"
)

# 反向索引：标签关键词 → ctx_key（模块加载时构建一次）
_TAG_TO_CTX: dict[str, str] = build_reverse_index()


def fill_label_slots(template: str, task) -> str:
    """基于标签的槽位填充。扫描模板中的"标签："模式，按映射表从上下文取值填充。

    填充规则：
    - 模板行匹配到已知标签 → 替换为该标签对应的值（冒号后空白处填入）。
    - 标签在映射表中但上下文无值 → 保留原标签行（留空，用户手动填）。
    - 标签不在映射表中 → 原样保留。
    - 非标签行（正文、法律措辞）→ 原样保留。

    示例：
        输入:  "投 标 人：\\n地 址："
        输出:  "投 标 人：北京XX科技有限公司\\n地 址：北京市海淀区XX路1号"
    """
    if not template:
        return template or ""
    ctx = build_fill_context(task)
    if not ctx:
        return template or ""

    lines = (template or "").split("\n")
    filled = []
    for line in lines:
        # 先尝试匹配纯标签行（"标签："后无内容）
        m = _LABEL_LINE_RE.match(line)
        if m:
            prefix, label = m.group(1), m.group(2).strip()
            ctx_key = _match_label(label)
            if ctx_key:
                val = ctx.get(ctx_key, "")
                if val:
                    filled.append(f"{prefix}{label}：{val}")
                else:
                    filled.append(line)  # 无值 → 保留原行
                continue

        # 再尝试匹配行内标签（"标签：占位符"）
        m2 = _INLINE_LABEL_RE.match(line)
        if m2:
            prefix, label, placeholder = m2.group(1), m2.group(2).strip(), m2.group(3)
            ctx_key = _match_label(label)
            if ctx_key:
                val = ctx.get(ctx_key, "")
                if val:
                    # 有值则替换占位符部分，无值则保留原行
                    filled.append(f"{prefix}{label}：{val}")
                else:
                    filled.append(line)
                continue

        filled.append(line)
    return "\n".join(filled)


def _match_label(label: str) -> Optional[str]:
    """标签 → ctx_key 模糊匹配。

    策略：
    1. 精确匹配（去空格后）
    2. 子串匹配（标签关键词被包含在 label 中，长词优先）
    """
    normalized = label.replace(" ", "").replace("　", "")
    if not normalized:
        return None

    # 精确匹配
    if normalized in _TAG_TO_CTX:
        return _TAG_TO_CTX[normalized]

    # 子串匹配（长词优先，避免短词过早匹配）
    best_key, best_len = None, 0
    for tag, ctx_key in _TAG_TO_CTX.items():
        tag_norm = tag.replace(" ", "").replace("　", "")
        if tag_norm in normalized and len(tag_norm) > best_len:
            best_key, best_len = ctx_key, len(tag_norm)
    return best_key
