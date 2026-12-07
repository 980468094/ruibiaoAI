"""招标文件章节 node_type 分类器。

基于标题关键词 + 内容关键词的轻量规则分类，无需 LLM。
用于招标解析时为章节标注节点类型，驱动三源优先级(招标格式源)。
"""
from typing import Optional

# 标题关键词 → node_type(优先级从高到低匹配)
_TITLE_KEYWORDS: list[tuple[list[str], str]] = [
    (["营业执照", "资质证书", "许可证", "资质条件", "资格要求", "资格条件"], "qualification"),
    (["业绩", "类似项目", "工程业绩", "企业业绩", "业绩证明"], "performance"),
    (["项目经理", "项目管理人员", "主要人员", "拟派人员", "项目负责人", "技术负责人",
      "人员配备", "人员配置", "拟投入", "项目班子"], "personnel"),
    (["施工组织", "技术方案", "施工部署", "施工方案", "施工进度", "施工工艺",
      "施工方法", "施工技术", "专项方案", "进度计划"], "technical"),
    (["投标函", "投标报价", "商务标", "投标保证金", "法定代表人", "授权委托书",
      "投标书", "投标书附录", "开标一览表", "报价表"], "business"),
    (["项目管理机构", "项目管理", "质量保证", "安全管理", "环境保护", "文明施工",
      "质量管理体系", "安全管理体系", "管理体系", "组织架构"], "management"),
]

# 内容关键词 → node_type(标题无匹配时的回退)
_CONTENT_KEYWORDS: list[tuple[list[str], str]] = [
    (["建造师", "工程师", "项目经理", "技术负责人", "安全员", "质检员", "施工员",
      "职称证", "执业资格", "身份证", "学历证", "社保"], "personnel"),
    (["类似工程", "工程业绩", "项目名称", "合同金额", "竣工日期", "开工日期",
      "建设单位", "监理单位", "业绩表"], "performance"),
    (["营业执照", "资质证书", "许可证", "资质等级"], "qualification"),
    (["施工方法", "施工工艺", "施工流程", "技术措施", "施工方案", "机械设备"],
     "technical"),
    (["投标总价", "报价", "单价", "合价", "投标函", "元"], "business"),
    (["质量保证", "安全管理", "环境保护", "文明施工", "管理体系"], "management"),
]


def classify_node_type(title: str, content: str) -> str:
    """根据章节标题和内容判定 node_type。返回 qualification/performance/personnel/technical/business/management/other。"""
    title = (title or "").strip()
    content = (content or "").strip()

    # 1. 标题匹配
    for keywords, node_type in _TITLE_KEYWORDS:
        for kw in keywords:
            if kw in title:
                return node_type

    # 2. 内容匹配(取第一个命中的类型)
    for keywords, node_type in _CONTENT_KEYWORDS:
        for kw in keywords:
            if kw in content:
                return node_type

    return "other"


# 招标解析分析维度 name → node_type 映射
# 用于 analy_bid 解析流为每个分析维度标注类型，驱动三源优先级(招标格式源)
QUESTION_NODE_TYPE: dict[str, str] = {
    "all_info": "other",              # 项目执行摘要
    "evaluation_contract": "business", # 评标办法合同条款
    "business_format": "business",     # 商务投标文件格式
    "gc_info": "business",             # 商务投标文件格式(商务标)
    "qualification": "qualification",  # 资格要求
    "tech_requirements": "technical",  # 技术要求
    "jishu": "technical",              # 技术标(工程技术部分)
    "price_requirements": "business",  # 报价要求
    "bid_catalogue": "other",          # 标书目录
}
