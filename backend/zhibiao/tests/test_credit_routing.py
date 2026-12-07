"""credit_routing 单元测试：路由词表与 n-gram 打分。

词表回归用生产库实测的 42 条真实商务标章节标题。
"""
from datetime import date

from django.test import TestCase

from zhibiao.copilot_tools.credit_index import MaterialItem
from zhibiao.copilot_tools.credit_routing import (
    CATEGORY_KEYWORDS, route_categories, score_items, _ngrams,
)

# 生产库 zd_bid_doc 实测的真实商务标章节标题（去重后）
REAL_BUSINESS_TITLES = [
    "ISO14001环境管理体系认证证书", "ISO45001职业健康安全管理体系认证证书",
    "ISO9001质量管理体系认证证书", "业绩", "业绩汇总表", "业绩证明材料",
    "主要元器件及控制设备等部件质量", "仪器仪表及二次回路材质、性能及加工工艺",
    "价格标", "体系认证", "体系认证证书", "厂房和车间情况说明", "厂房和车间环境",
    "响应承诺函", "售后服务", "售后服务承诺", "商务技术标", "商务条款偏离表",
    "对应发票", "封面", "工装设备", "工装设备清单", "应急响应时间承诺",
    "开标一览表", "技术条款偏离表", "技术规范响应情况", "技术规范响应证明材料",
    "投标函", "提供中标设备基础图的响应承诺函", "柜体及母线材质、性能及加工工艺",
    "生产线及工艺流程", "生产线及工艺流程说明", "索引表", "组部件、配套件及材质",
    "设备配置说明一览表", "试验设备与试验能力", "试验设备型式试验能力证明",
    "资源实力", "资源实力证明材料", "销售合同", "销售合同及对应发票",
    "资格证明材料审查包",
]


def _item(title, category="qualification", type_label="", valid_to=None, key=None):
    return MaterialItem(
        key=key or f"{category}:1", category=category, title=title, number="",
        type_label=type_label, valid_to=valid_to, purpose="",
        content_excerpt="", file_url="http://x/y.jpg",
        search_text=f"{title} {type_label}".strip(),
    )


class TestNgrams(TestCase):
    def test_bigrams(self):
        self.assertEqual(_ngrams("体系认证", 2), {"体系", "系认", "认证"})

    def test_trigrams(self):
        self.assertEqual(_ngrams("体系认证", 3), {"体系认", "系认证"})

    def test_whitespace_ignored(self):
        self.assertEqual(_ngrams("体系 认证", 2), {"体系", "系认", "认证"})

    def test_short_text_falls_back_to_whole(self):
        self.assertEqual(_ngrams("证", 2), {"证"})

    def test_empty(self):
        self.assertEqual(_ngrams("", 2), set())


class TestRouteCategories(TestCase):
    def test_体系认证_routes_to_qualification(self):
        """回归点：'体系认证' 在原 classify_node_type 里落 other。"""
        self.assertIn("qualification", route_categories("体系认证"))

    def test_iso_env_cert_routes_to_qualification(self):
        """回归点：'ISO14001环境管理体系认证证书' 原被'管理体系'误吞成 management。"""
        self.assertIn("qualification", route_categories("ISO14001环境管理体系认证证书"))

    def test_资格证明材料审查包_routes_to_qualification(self):
        self.assertIn("qualification", route_categories("资格证明材料审查包"))

    def test_业绩_routes_to_performance(self):
        self.assertIn("performance", route_categories("业绩证明材料"))

    def test_销售合同及对应发票_routes_to_performance(self):
        self.assertIn("performance", route_categories("销售合同及对应发票"))

    def test_型式试验能力证明_routes_to_other_material(self):
        self.assertIn("other_material", route_categories("试验设备型式试验能力证明"))

    def test_资源实力_routes_to_multi(self):
        cats = route_categories("资源实力证明材料")
        self.assertTrue({"qualification", "personnel", "performance"} & cats)

    def test_unknown_title_returns_empty(self):
        self.assertEqual(route_categories("封面"), set())

    # --- 负向回归：裸子串陷阱 ---

    def test_守合同重信用_routes_to_honor_not_performance(self):
        """回归 1：performance 的裸 '合同' 是 honor '守合同重信用' 的子串。

        词序不同时两个方向都会错：'守合同重信用企业证书' 误加 performance，
        '重合同守信用单位' 则整条 honor 路由丢失。此处两个都断言死。
        """
        cats = route_categories("重合同守信用单位")
        self.assertIn("honor", cats)
        self.assertNotIn("performance", cats)

        cert = route_categories("守合同重信用企业证书")
        self.assertEqual(cert, {"honor"})

    def test_technical_prose_does_not_route_to_honor(self):
        """回归 2：裸 '先进'/'优秀'/'示范' 会被普通技术表述命中。

        route_categories 连 context_text 一起扫，设备/工艺章节会出现
        '采用先进技术和设备' 这类措辞，不得因此给荣誉材料加权。
        """
        for prose in ("采用先进技术和设备", "生产设备先进性", "工艺先进性说明"):
            self.assertNotIn("honor", route_categories(prose), msg=prose)
        # 同时确认真正的荣誉证书仍能路由到 honor
        self.assertIn("honor", route_categories("优秀企业证书"))
        self.assertIn("honor", route_categories("守合同重信用企业"))

    def test_技术规范与元器件章节_routes_to_other_material(self):
        """回归 3：这三条真实章节原先 route 为空集，拿不到任何类别加权。"""
        for title in (
            "技术规范响应情况",
            "技术规范响应证明材料",
            "主要元器件及控制设备等部件质量",
        ):
            self.assertIn("other_material", route_categories(title), msg=title)

    # --- Fix wave 2：honor 召回补齐 + other_material 的技术规范散文陷阱 ---

    # 收窄裸形容词后丢失的真实荣誉名：'优秀/先进/示范' 后面跟的不是"企业/单位"。
    WIDENED_HONOR_TITLES = (
        "全国优秀施工企业", "优秀供应商", "先进科技企业", "示范工程",
        "重合同、守信用单位",   # 顿号形式，收窄前后都落空
    )

    def test_widened_honor_forms_route_to_honor(self):
        """回归 4：收窄为证书体时漏掉的真实荣誉名，必须全部仍能路由到 honor。

        这五条都是真实荣誉/奖项名，不能因为防散文误命中就把它们一起丢掉。
        顿号形式单列断言集合相等——顺带钉死 performance 的 '合同' 不在这里泄漏。
        """
        for title in self.WIDENED_HONOR_TITLES:
            self.assertIn("honor", route_categories(title), msg=title)
        self.assertEqual(route_categories("重合同、守信用单位"), {"honor"})

    def test_honor_list_keeps_no_bare_adjective(self):
        """护栏：widening 不得把裸形容词加回 honor 词表。

        "先进/优秀/示范" 一旦作为独立词条出现，route_categories 扫 context_text
        时会命中 "采用先进技术和设备""生产设备先进性" 这类普通技术表述。
        这里把"只收限定搭配"的决定钉死在词表层面，比逐条断言更难绕过。
        """
        for bare in ("先进", "优秀", "示范"):
            self.assertNotIn(bare, CATEGORY_KEYWORDS["honor"], msg=bare)

    def test_技术规范_prose_does_not_route_to_other_material(self):
        """回归 5：other_material 的关键词是 '技术规范响应'，不是裸 '技术规范'。

        context_text 是章节模板/写作要点，"满足技术规范要求" 这类措辞很常见；
        裸 '技术规范' 会给这些章节错误加 other_material 权重，与裸 '先进' 同类。
        """
        # 词表层面钉死：不得留裸 '技术规范'
        self.assertNotIn("技术规范", CATEGORY_KEYWORDS["other_material"])

        # 纯散文串：不匹配任何类别，连 other_material 都不该出现
        self.assertEqual(route_categories("满足技术规范要求"), set())
        self.assertNotIn("other_material", route_categories("满足技术规范要求"))

        # 含其它合法关键词的散文：只断言"技术规范没带来任何增量"，
        # 不写 blanket assertNotIn（'检测报告' 本就该路由到 other_material）。
        with_kw = route_categories("满足技术规范要求，附检测报告")
        without_kw = route_categories("满足要求，附检测报告")
        self.assertIn("other_material", with_kw)
        self.assertEqual(with_kw, without_kw)

    def test_iso_认证证书_not_inflated_into_other_material(self):
        """护栏：不得为了补质量章节而加裸 '质量'。

        '质量' 是 '质量管理体系认证证书' 的子串，一旦加入 other_material，
        每个 ISO 章节都会被错误抬高。此处把该决定钉死。
        """
        for iso in (
            "ISO9001质量管理体系认证证书",
            "ISO14001环境管理体系认证证书",
            "ISO45001职业健康安全管理体系认证证书",
        ):
            self.assertNotIn("other_material", route_categories(iso), msg=iso)
            self.assertIn("qualification", route_categories(iso), msg=iso)

    def test_all_real_titles_route_without_error(self):
        """42 条真实标题全跑一遍，不得抛异常。"""
        for t in REAL_BUSINESS_TITLES:
            route_categories(t)

    def test_all_real_titles_count_is_42(self):
        """护栏：REAL_BUSINESS_TITLES 与文档所述条数一致。"""
        self.assertEqual(len(REAL_BUSINESS_TITLES), 42)


class TestScoreItems(TestCase):
    def test_体系认证_ranks_matching_type_higher(self):
        items = [
            _item("质量管理体系认证证书", type_label="体系认证"),
            _item("营业执照", type_label="许可执照类"),
        ]
        ranked = score_items("体系认证", "", items)
        self.assertEqual(ranked[0][0].title, "质量管理体系认证证书")

    def test_营业执照_matches_company_item(self):
        items = [
            _item("营业执照", category="company", type_label="企业基本信息"),
            _item("型式试验报告", category="other_material", type_label="质量检测报告类"),
        ]
        ranked = score_items("营业执照", "", items)
        self.assertEqual(ranked[0][0].category, "company")

    def test_empty_items(self):
        self.assertEqual(score_items("体系认证", "", []), [])

    def test_no_match_still_returns_all_items(self):
        """路由与 n-gram 都不中时仍返回全部条目，由上层预算截断。"""
        items = [_item("完全不相关的东西"), _item("另一个无关材料")]
        self.assertEqual(len(score_items("封面", "", items)), 2)

    def test_context_text_contributes(self):
        items = [
            _item("型式试验合格证书", category="other_material"),
            _item("营业执照", category="company"),
        ]
        ranked = score_items("证明材料", "需要附型式试验报告", items)
        self.assertEqual(ranked[0][0].category, "other_material")

    def test_expired_item_ranked_below_valid_peer(self):
        items = [
            _item("体系认证证书A", type_label="体系认证", valid_to=date(2020, 1, 1)),
            _item("体系认证证书B", type_label="体系认证", valid_to=date(2099, 1, 1)),
        ]
        ranked = score_items("体系认证", "", items)
        self.assertEqual(ranked[0][0].title, "体系认证证书B")

    def test_equal_scores_break_ties_by_key_deterministically(self):
        """同分（全 0）条目必须按 key 稳定排序，且与输入顺序无关。

        credit_index 的 queryset 没有 order_by，15/42 条真实标题会落到全 0
        分这条路径；若排序只按分数，Top-K 会随 DB 返回顺序漂移。
        """
        items = [
            _item("无关材料C", key="qualification:3"),
            _item("无关材料A", key="qualification:1"),
            _item("无关材料B", key="qualification:2"),
        ]
        ranked = score_items("封面", "", items)
        self.assertEqual(len(ranked), 3)
        self.assertEqual([it.key for it, _ in ranked],
                         ["qualification:1", "qualification:2", "qualification:3"])
        # 分数确实全相等，测的才是 tie-break 而非主排序
        self.assertEqual({round(s, 12) for _, s in ranked}, {0.0})

        shuffled = [items[2], items[0], items[1]]
        self.assertEqual([it.key for it, _ in score_items("封面", "", shuffled)],
                         ["qualification:1", "qualification:2", "qualification:3"])

    def test_returned_length_always_matches_input(self):
        """自审：score_items 不做任何过滤，长度恒等于输入。"""
        items = [
            _item("完全不相关的东西", key="qualification:1"),
            _item("另一个无关材料", key="qualification:2"),
            _item("体系认证证书", type_label="体系认证", key="qualification:3"),
        ]
        for title, ctx in (("封面", ""), ("体系认证", "模板正文"), ("", ""),
                           ("销售合同", "需要附发票"), ("技术规范响应情况", "附检测报告")):
            self.assertEqual(len(score_items(title, ctx, items)), len(items),
                             msg=f"{title!r}")
            self.assertEqual(score_items(title, ctx, []), [])
