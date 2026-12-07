"""标签 → 上下文 key 映射表。

匹配规则：模板行中出现"标签关键词"即视为匹配，将该行空白处填充对应 ctx key 的值。
同义标签映射到同一 ctx_key（如"投标人"/"投标单位"/"单位名称" → company_name）。
"""
from typing import Dict, List

# 标签关键词列表 → ctx_key
# 同一 ctx_key 可有多个同义标签（按出现频率排序，高频在前）
LABEL_TO_CTX: Dict[str, List[str]] = {
    # ── 公司信息（CompanyInfo） ──
    "company_name": [
        "投标单位", "投标人", "单位名称", "公司名称", "企业名称",
        "我方", "本公司", "乙方",
    ],
    "uscc": [
        "统一社会信用代码", "信用代码", "统一信用代码",
    ],
    "legal_person": [
        "法定代表人", "法人",
    ],
    "enterprise_type": [
        "企业类型", "单位性质", "经济性质",
    ],
    "address": [
        "住所", "地址", "企业住所", "注册地址", "经营地址",
    ],
    "established_at": [
        "成立时间", "成立日期", "注册时间",
    ],
    "business_term": [
        "经营期限", "营业期限", "有效期",
    ],
    "registered_capital": [
        "注册资本", "注册资金",
    ],
    "business_scope": [
        "经营范围",
    ],
    "bank_name": [
        "开户行", "开户银行",
    ],
    "bank_account": [
        "账号", "银行账号", "开户账号",
    ],
    "registration_authority": [
        "登记机关",
    ],
    # ── 人员信息（Staff - 法定代表人） ──
    "staff_name": [
        "姓名", "法人代表姓名",
    ],
    "gender": [
        "性别",
    ],
    "age": [
        "年龄", "年纪",
    ],
    "position": [
        "职务", "职位", "岗位",
    ],
    "phone": [
        "电话", "联系电话", "手机号码",
    ],
}


def build_reverse_index() -> Dict[str, str]:
    """构建反向索引：标签关键词 → ctx_key。"""
    return {
        label: ctx_key
        for ctx_key, labels in LABEL_TO_CTX.items()
        for label in labels
    }
