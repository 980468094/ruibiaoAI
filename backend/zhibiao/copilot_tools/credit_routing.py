"""商务标资信材料的路由加权与本地 n-gram 打分。

为什么不复用 knowledge_base 的 BM25Reranker：其 _tokenize 用
re.findall(r'[\\u4e00-\\u9fff]+', text) 把**整段连续中文当成一个 token**，
标题 'ISO14001环境管理体系认证证书' 会切成 '环境管理体系认证证书' 整体，
无法与库中 '质量管理体系认证证书' 匹配。它面向长文本块设计，不适用于
短标题↔短材料名。故此处自建 2-gram/3-gram 重叠打分，无新依赖。

设计约束：路由**只做加权、不做硬过滤**——词表未覆盖时退化为纯 n-gram
打分，保证不会一条不取。
"""
import re
from datetime import date

from .credit_index import MaterialItem

# 章节标题/模板文本 → 材料类别关键词表。
# 依据生产库实测的 42 条真实商务标章节标题重建，覆盖原 classify_node_type
# 落 other 的项（体系认证/资源实力/资格证明材料/型式试验能力/销售合同及发票）。
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    # 只放指向「营业执照 / 公司主体资料」本体的词。刻意不收 "公章"/"法人签章"/
    # "开户许可"/"基本存款账户"：这些词出现在写作要点里（如"…复印件并加盖投标人
    # 公章"）会把整章误路由到 company，而 company 类目下的唯一材料是营业执照。
    # 实测任务 169「110kV变压器型式试验报告」章节就是这样被误路由，
    # 连同 round2 的跨类别填充把营业执照顶成了 [[M1]]。
    "company": [
        "营业执照", "企业基本信息", "公司概况", "公司简介", "企业简介",
    ],
    "qualification": [
        "资质", "资格", "体系认证", "管理体系", "认证证书", "许可证",
        "许可执照", "ISO", "CNAS", "资信等级", "信用等级", "资信证明",
        "资格证明材料", "证明文件", "安标", "型式认可", "安全生产许可证",
        "资格证明材料审查包",
    ],
    "personnel": [
        "人员", "项目经理", "负责人", "技术负责人", "拟派", "拟投入",
        "项目班子", "人员配备", "人员配置", "授权代表", "法定代表人",
        "身份证明", "职称", "执业", "社保", "组织架构", "资源实力",
    ],
    "performance": [
        # 注意：不放裸 "合同"——它是 honor 的 "守合同重信用" 的子串，
        # 会把 "守合同重信用企业证书" 误判为业绩、把 "重合同守信用单位"
        # 的荣誉路由整个吞掉。"销售合同" 已覆盖真实业绩合同场景。
        "业绩", "类似项目", "工程业绩", "销售合同", "供货业绩",
        "业绩证明", "发票", "中标通知", "验收", "资源实力",
    ],
    "finance": [
        "财务", "审计报告", "审计", "纳税", "完税", "财务报表",
        "资产负债表", "利润表", "现金流量表", "银行资信",
    ],
    "honor": [
        # 不用裸形容词（先进/优秀/示范）：route_categories 会连 context_text
        # 一起扫，裸词会被 "采用先进技术和设备""生产设备先进性" 这类普通
        # 技术表述命中，给设备/工艺章节错误地加荣誉权重。收窄为证书体。
        "荣誉", "获奖", "奖项", "表彰",
        "先进单位", "先进企业", "优秀企业", "优秀单位",
        "示范单位", "示范企业",
        # 收窄后仍漏掉的真实荣誉名（"优秀/先进/示范" 后面跟的不是"企业/单位"）。
        # 逐条显式补回，保持"限定搭配"而非"裸词"——下列词均不会出现在
        # 普通技术表述里，故不会重新引入上面的误命中。
        "优秀施工企业", "优秀供应商", "先进科技企业", "示范工程",
        "守合同重信用", "重合同守信用", "重合同、守信用",
        "专精特新", "高新技术",
    ],
    "patent": [
        "专利", "知识产权", "软件著作权", "软著", "发明", "实用新型",
        "外观设计",
    ],
    "other_material": [
        "检测报告", "试验报告", "型式试验", "试验合格", "合格证", "检验",
        "质量检测", "产品认证", "试验能力", "试验设备", "仪器仪表",
        "材质", "性能", "工艺", "工装设备", "生产线", "厂房", "车间",
        "一般纳税人", "信用中国", "裁判文书", "经营异常", "失信",
        # 补三条落不到路由的真实章节（技术规范响应情况 / 技术规范响应证明材料 /
        # 主要元器件及控制设备等部件质量），其材料为检测报告/型式试验/元器件
        # 质量证明。刻意不加裸 "质量"——它是 "质量管理体系认证证书" 的子串，
        # 会给每个 ISO 章节错误抬高 other_material。
        # 同理用 "技术规范响应" 而非裸 "技术规范"——后者是写作要点里的普通
        # 措辞（"满足技术规范要求"），会像裸 "先进/优秀" 一样污染其他类别。
        "技术规范响应", "元器件", "部件质量",
    ],
    "staff_certificate": [
        "人员证书", "执业资格", "职业资格", "建造师", "工程师", "证件",
    ],
}

# 字段权重：title 最高，content_excerpt 最低
_FIELD_WEIGHTS = {
    "title": 1.0,
    "type_label": 0.5,
    "purpose": 0.3,
    "content_excerpt": 0.2,
}
_GRAM_WEIGHTS = {2: 1.0, 3: 1.6}   # 3-gram 命中比 2-gram 更有信息量
_TITLE_QUERY_WEIGHT = 2.0          # 章节标题比模板正文更重要
_CONTEXT_QUERY_WEIGHT = 1.0
_ROUTE_BOOST = 1.5                 # 路由命中类别的加权
_VALID_BONUS = 0.1                 # 未过期条目的轻微加权
_EXPIRED_PENALTY = 0.9             # 已过期条目降权（不剔除）
_ROUTE_FLOOR = 0.01                # 路由命中但无字面重叠时的基准分

_WS_RE = re.compile(r"\s+")


def _ngrams(text: str, n: int) -> set[str]:
    """生成字符 n-gram。去空白、转小写；文本短于 n 时退化为整串。"""
    t = _WS_RE.sub("", (text or "").lower())
    if not t:
        return set()
    if len(t) < n:
        return {t}
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def _overlap(query_grams: set[str], doc_text: str) -> float:
    """query n-gram 在 doc_text 中的命中比例。"""
    if not query_grams:
        return 0.0
    doc = _WS_RE.sub("", (doc_text or "").lower())
    if not doc:
        return 0.0
    hit = sum(1 for g in query_grams if g in doc)
    return hit / len(query_grams)


# 只在**章节标题**里命中才路由的类目。
# 这些类目下的材料是"独占"的：company 类目下唯一一条就是营业执照。而写作要点
# 常把它当"报告包含哪些栏目"的顺带词写出来——实测「1.7 全国企业信用信息公示系统
# 报告」的要点含「报告包含**营业执照**信息、列入经营异常名录…」，整章于是被误路由
# 到 company，营业执照拿到 [[M1]]，顶替了本该输出的公示系统报告。
# 收窄到标题后：仅标题「…”公示系统报告”」→ 路由为空，不再凭空引入营业执照。
_TITLE_ONLY_CATEGORIES = frozenset({"company"})


def route_categories(query_text: str, title_text: str | None = None) -> set[str]:
    """按关键词表判定材料类别。不做硬过滤，仅作打分加权来源。

    title_text：章节标题。`_TITLE_ONLY_CATEGORIES` 里的类目只认它；传 None 时
    退化为"整段文本都算标题"，保持单参调用的既有语义（词表单测依赖此行为）。
    """
    text = query_text or ""
    if not text:
        return set()
    lower = text.lower()
    title_lower = (text if title_text is None else (title_text or "")).lower()
    hit: set[str] = set()
    for category, keywords in CATEGORY_KEYWORDS.items():
        source = title_lower if category in _TITLE_ONLY_CATEGORIES else lower
        for kw in keywords:
            if kw.lower() in source:
                hit.add(category)
                break
    return hit


def score_items(
    title: str, context_text: str, items: list[MaterialItem],
) -> list[tuple[MaterialItem, float]]:
    """对全部条目打分，按分数降序返回 (item, score)。

    章节标题权重高于 context_text（模板/写作要点）。分数可为 0；不做任何
    过滤，保证不会一条不取，由调用方按预算截断。
    """
    if not items:
        return []
    title_grams = {n: _ngrams(title, n) for n in _GRAM_WEIGHTS}
    ctx_grams = {n: _ngrams(context_text, n) for n in _GRAM_WEIGHTS}
    # 查询侧 n-gram 并集只与查询有关，与 item 无关：循环外算一次。
    q_grams_by_n = {n: title_grams[n] | ctx_grams[n] for n in _GRAM_WEIGHTS}
    routed = route_categories(f"{title}\n{context_text}", title_text=title)
    today = date.today()

    scored: list[tuple[MaterialItem, float]] = []
    for item in items:
        # 查询侧权重：标题 > context
        score = 0.0
        for n, gram_weight in _GRAM_WEIGHTS.items():
            score += gram_weight * (
                _TITLE_QUERY_WEIGHT * _overlap(title_grams[n], item.search_text)
                + _CONTEXT_QUERY_WEIGHT * _overlap(ctx_grams[n], item.search_text)
            )
        # 字段侧权重：title > type_label > purpose > content_excerpt
        for field_name, field_weight in _FIELD_WEIGHTS.items():
            doc_text = getattr(item, field_name, "") or ""
            if not doc_text:
                continue
            field_score = 0.0
            for n, gram_weight in _GRAM_WEIGHTS.items():
                q_grams = q_grams_by_n[n]
                if q_grams:
                    field_score += gram_weight * _overlap(q_grams, doc_text)
            score += field_weight * field_score

        if item.category in routed:
            score *= _ROUTE_BOOST
            if score == 0:
                score = _ROUTE_FLOOR   # 路由命中但无字面重叠，避免被完全淹没

        if item.valid_to:
            if item.valid_to >= today:
                score += _VALID_BONUS
            else:
                score *= _EXPIRED_PENALTY

        scored.append((item, score))

    # 分数降序；同分用稳定 key 兜底，避免 credit_index 无 order_by 时
    # 依赖 DB 返回顺序导致 Top-K 跨次运行不可复现。
    scored.sort(key=lambda pair: (-pair[1], pair[0].key))
    return scored
