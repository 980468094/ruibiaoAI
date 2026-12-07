"""字数预算纯函数测试。

覆盖 spec §4.1 的计数口径、§4.1.1 的页→字换算。

计数规则（规范出处 `word_budget.count_words`）：汉字、中文标点各计 1，
英文/数字串每整串计 1，其余（空白、英文字标点、markdown 结构符、HTML 标签）不计。
本文件里每条断言的期望值都按该规则逐字手算得出。
"""
from django.test import SimpleTestCase

from zhibiao.services.word_budget import (
    BASE_WORDS_PER_PAGE,
    MIN_WORDS_PER_PAGE,
    allocate_by_structure,
    count_words,
    leaf_range,
    pages_to_words,
    plan_chapter_targets,
    plan_leaf_grouping,
    target_leaves,
    words_per_page,
)


class TestCountWords(SimpleTestCase):
    def test_pure_chinese(self):
        # 技术方案编写 = 6 汉字
        self.assertEqual(count_words("技术方案编写"), 6)

    def test_chinese_punctuation_counts(self):
        # 技术方案编写 = 6 汉字；，。 = 2 中文标点
        self.assertEqual(count_words("技术方案，编写。"), 8)

    def test_ideographic_space_not_counted(self):
        # 技术方案 = 4 汉字；　(U+3000) 表意空格不计入
        self.assertEqual(count_words("技术　方案"), 4)

    def test_latin_word_counts_once(self):
        # ISO / 9001 / quality 三个字母数字串 → 3；中间的英文字标点 , 与空格不计
        self.assertEqual(count_words("ISO 9001, quality"), 3)

    def test_markdown_markers_not_counted(self):
        # ## 与 ** 不计入；技术方案重点 = 6 汉字
        self.assertEqual(count_words("## 技术方案\n**重点**"), 6)

    def test_html_tags_stripped(self):
        # <p> </p> 剥掉后只剩 技术方案 = 4 汉字
        self.assertEqual(count_words("<p>技术方案</p>"), 4)

    def test_html_entities_unescaped_then_counted(self):
        # &lt;p&gt; 解码成 <p> 后被当标签剥掉，只剩 技术方案 = 4 汉字
        self.assertEqual(count_words("&lt;p&gt;技术方案&lt;/p&gt;"), 4)

    def test_markdown_table(self):
        md = "| 项目 | 参数 |\n|---|---|\n| 电压 | 10kV |"
        # 汉字：项目参数电压 = 6；10kV 连续字母数字串 = 1；| 与 --- 不计
        self.assertEqual(count_words(md), 7)

    def test_empty_and_none(self):
        self.assertEqual(count_words(""), 0)
        self.assertEqual(count_words(None), 0)
        self.assertEqual(count_words(123), 0)

    def test_unbalanced_tag_does_not_crash(self):
        # 残缺标签不应抛异常，且按字面计数：
        # 技术方案未闭合 = 7 汉字；未闭合的 <p 里的 p 是字母数字串 = 1 → 共 8
        self.assertEqual(count_words("技术方案 <p 未闭合"), 8)

    def test_fullwidth_punctuation_counts(self):
        # （ = 1 标点；一 = 1 汉字；） = 1 标点；， = 1 标点；二 = 1 汉字 → 共 5
        self.assertEqual(count_words("（一），二"), 5)


class TestWordsPerPage(SimpleTestCase):
    def test_no_table_no_flow_no_layout(self):
        # 720 × 1.00
        self.assertEqual(words_per_page(0, 0, 0), 720)

    def test_default_form_combo_is_486(self):
        # 前端表单默认 bid_layout=0, bid_table=1, bid_flow=1 → 720 × 0.75 × 0.90 = 486
        self.assertEqual(words_per_page(0, 1, 1), 486)

    def test_moderate_table_no_flow(self):
        # 720 × 0.75
        self.assertEqual(words_per_page(0, 1, 0), 540)

    def test_heavy_table_no_flow(self):
        # 720 × 0.55
        self.assertEqual(words_per_page(0, 2, 0), 396)

    def test_heavy_table_with_flow(self):
        # 720 × 0.55 × 0.90 = 356.4 → int() 截断 = 356
        self.assertEqual(words_per_page(0, 2, 1), 356)

    def test_rich_layout_heavy_table_flow(self):
        # 720 × 0.55 × 0.90 × 0.85 = 302.94 → int() 截断 = 302（未触底 300）
        self.assertEqual(words_per_page(1, 2, 1), 302)

    def test_floor_is_enforced(self):
        # 人为把系数压到极低，必须被 MIN_WORDS_PER_PAGE 兜住
        from zhibiao.services import word_budget
        original = word_budget.TABLE_FACTOR
        try:
            word_budget.TABLE_FACTOR = {0: 0.001, 1: 0.001, 2: 0.001}
            self.assertEqual(words_per_page(1, 2, 1), MIN_WORDS_PER_PAGE)
        finally:
            word_budget.TABLE_FACTOR = original

    def test_unknown_table_value_falls_back_to_no_table(self):
        self.assertEqual(words_per_page(0, 99, 0), BASE_WORDS_PER_PAGE)

    def test_garbage_inputs_return_base_instead_of_raising(self):
        """三个入参一律走 ``_to_int``：异常输入按 0 处理，不抛异常。

        此前 ``bid_flow`` / ``bid_layout`` 是裸 ``int(...)``，
        ``words_per_page(0, 0, "abc")`` 会抛 ``ValueError``，与同模块
        「异常输入返回 0 / 不抛异常」的契约相悖（``bid_table`` 有 try/except）。
        """
        self.assertEqual(words_per_page(0, 0, "abc"), BASE_WORDS_PER_PAGE)
        self.assertEqual(words_per_page("abc", 0, 0), BASE_WORDS_PER_PAGE)
        self.assertEqual(words_per_page(0, "abc", 0), BASE_WORDS_PER_PAGE)
        self.assertEqual(words_per_page(None, None, None), BASE_WORDS_PER_PAGE)
        # float('inf') 会触发 OverflowError，同样必须被吞掉
        self.assertEqual(words_per_page(float("inf"), float("inf"), float("inf")),
                         BASE_WORDS_PER_PAGE)

    def test_numeric_strings_still_select_the_factor(self):
        """归一化只吞异常输入，不改变可转换值的档位选择。"""
        self.assertEqual(words_per_page("1", "2", "1"), 302)   # 与 (1, 2, 1) 同档
        self.assertEqual(words_per_page("0", "1", "1"), 486)   # 与 (0, 1, 1) 同档


class TestPagesToWords(SimpleTestCase):
    def test_basic(self):
        self.assertEqual(pages_to_words(40, 0, 1, 1), 40 * 486)

    def test_zero_and_negative(self):
        self.assertEqual(pages_to_words(0, 0, 1, 1), 0)
        self.assertEqual(pages_to_words(-5, 0, 1, 1), 0)

    def test_none_and_garbage(self):
        self.assertEqual(pages_to_words(None, 0, 1, 1), 0)
        self.assertEqual(pages_to_words("abc", 0, 1, 1), 0)

    def test_string_number_tolerated(self):
        self.assertEqual(pages_to_words("40", 0, 1, 1), 40 * 486)


class TestPlanChapterTargets(SimpleTestCase):
    def test_returns_full_lookup_table(self):
        from zhibiao.services.word_budget import MAX_PRIMARY_CHAPTERS
        table = plan_chapter_targets(19440)
        self.assertEqual(sorted(table.keys()), list(range(1, MAX_PRIMARY_CHAPTERS + 1)))

    def test_more_chapters_means_fewer_children(self):
        table = plan_chapter_targets(19440)
        self.assertGreaterEqual(table[4], table[12])

    def test_single_chapter_gets_all_children(self):
        # 19440 / 1 / 1600 ≈ 12.15 → 12
        self.assertEqual(plan_chapter_targets(19440)[1], 12)

    def test_never_below_one(self):
        table = plan_chapter_targets(19440)
        self.assertTrue(all(v >= 1 for v in table.values()))

    def test_zero_or_negative_returns_empty(self):
        self.assertEqual(plan_chapter_targets(0), {})
        self.assertEqual(plan_chapter_targets(-100), {})


class TestPlanLeafGrouping(SimpleTestCase):
    """三级结构门槛：每章叶子数 ≥ THREE_LEVEL_MIN_LEAVES（单章预算 >8000 字）才给分组建议。"""

    def test_below_threshold_returns_none(self):
        self.assertIsNone(plan_leaf_grouping(5))
        self.assertIsNone(plan_leaf_grouping(1))

    def test_at_threshold_gives_balanced_groups(self):
        # 6 叶子：√6≈2.45 → G=2，S=ceil(6/2)=3
        self.assertEqual(plan_leaf_grouping(6), (2, 3))

    def test_grouping_covers_all_leaves(self):
        for k in range(6, 40):
            g, s = plan_leaf_grouping(k)
            self.assertGreaterEqual(g, 2)
            self.assertGreaterEqual(g * s, k)

    def test_invalid_inputs(self):
        self.assertIsNone(plan_leaf_grouping(None))
        self.assertIsNone(plan_leaf_grouping("abc"))
        self.assertIsNone(plan_leaf_grouping(0))


class TestTargetLeaves(SimpleTestCase):
    def test_basic(self):
        # 19440 / 12 / 1600 ≈ 1.0125 → 1
        self.assertEqual(target_leaves(19440, 12), 1)
        # 19440 / 4 / 1600 ≈ 3.04 → 3
        self.assertEqual(target_leaves(19440, 4), 3)

    def test_never_below_one(self):
        self.assertEqual(target_leaves(100, 50), 1)

    def test_invalid_inputs(self):
        self.assertEqual(target_leaves(0, 10), 1)
        self.assertEqual(target_leaves(19440, 0), 1)


class TestAllocateByStructure(SimpleTestCase):
    def test_proportional_to_leaf_count(self):
        # 3 章，叶子数 1 / 2 / 3，总叶子 6 → 每片叶子 12000/6 = 2000
        alloc = allocate_by_structure(12000, {"a": 1, "b": 2, "c": 3})
        self.assertEqual(alloc["a"]["leaf_words"], 2000)
        self.assertEqual(alloc["b"]["leaf_words"], 2000)
        self.assertEqual(alloc["c"]["leaf_words"], 2000)

    def test_zero_leaf_count_treated_as_one(self):
        alloc = allocate_by_structure(3200, {"a": 0, "b": 1})
        self.assertEqual(alloc["a"]["leaves"], 1)
        self.assertEqual(alloc["a"]["leaf_words"], 1600)

    def test_chapter_words_track_leaf_count(self):
        alloc = allocate_by_structure(12000, {"a": 1, "b": 2, "c": 3})
        self.assertEqual(alloc["a"]["chapter_words"], 2000)
        self.assertEqual(alloc["c"]["chapter_words"], 6000)

    def test_floor_applied(self):
        # 3200/2=1600 不触发；用更小总量触发下限
        alloc = allocate_by_structure(1000, {"a": 1, "b": 1})
        self.assertEqual(alloc["a"]["leaf_words"], 800)

    def test_cap_applied(self):
        # 单章 1 片叶子但预算极大 → 封顶
        alloc = allocate_by_structure(60000, {"a": 1})
        self.assertEqual(alloc["a"]["leaf_words"], 10000)

    def test_total_matches_for_balanced_case(self):
        alloc = allocate_by_structure(19440, {"a": 3, "b": 3})
        total = sum(v["chapter_words"] for v in alloc.values())
        self.assertEqual(total, 19440)

    def test_invalid_leaf_counts(self):
        alloc = allocate_by_structure(3200, {"a": None, "b": "x"})
        self.assertEqual(alloc["a"]["leaves"], 1)
        self.assertEqual(alloc["b"]["leaves"], 1)

    def test_empty_inputs(self):
        self.assertEqual(allocate_by_structure(0, {"a": 1}), {})
        self.assertEqual(allocate_by_structure(1000, {}), {})


class TestLeafRange(SimpleTestCase):
    def test_basic(self):
        self.assertEqual(leaf_range(1600), (1280, 2000))

    def test_zero(self):
        self.assertEqual(leaf_range(0), (0, 0))

    def test_invalid(self):
        self.assertEqual(leaf_range(None), (0, 0))


class TestAllocationEdgeCases(SimpleTestCase):
    """补充边界：非数值总量、负叶子数。期望值同样逐条手算。"""

    def test_negative_and_none_totals_yield_empty(self):
        self.assertEqual(allocate_by_structure(-100, {"a": 1}), {})
        self.assertEqual(allocate_by_structure(None, {"a": 1}), {})

    def test_negative_leaf_count_treated_as_one(self):
        # 叶子数 -3 → max(1, -3) = 1；单章独占 3200 字，3200//1 = 3200（未触上下限）
        alloc = allocate_by_structure(3200, {"a": -3})
        self.assertEqual(alloc["a"]["leaves"], 1)
        self.assertEqual(alloc["a"]["chapter_words"], 3200)
        self.assertEqual(alloc["a"]["leaf_words"], 3200)

    def test_non_numeric_total(self):
        self.assertEqual(plan_chapter_targets(None), {})
        self.assertEqual(plan_chapter_targets("abc"), {})

    def test_target_leaves_non_numeric(self):
        self.assertEqual(target_leaves(None, None), 1)

    def test_leaf_range_negative_and_garbage(self):
        self.assertEqual(leaf_range(-5), (0, 0))
        self.assertEqual(leaf_range("x"), (0, 0))


class TestClampLogging(SimpleTestCase):
    """spec §4.1：MIN/MAX_WORDS_PER_LEAF 只是兜底保险，**触发即需记日志**。"""

    LOGGER = "zhibiao.services.word_budget"

    def test_floor_clamp_logs_warning(self):
        # 1000 字 / 2 片叶子 → 原始叶片预算 500，低于下限 800 → 触发兜底
        with self.assertLogs(self.LOGGER, level="WARNING") as ctx:
            alloc = allocate_by_structure(1000, {"a": 1, "b": 1})
        # 记日志不改变返回值：仍然 clamp 到下限
        self.assertEqual(alloc["a"]["leaf_words"], 800)
        self.assertEqual(alloc["b"]["leaf_words"], 800)
        self.assertTrue(
            any("clamp" in record.getMessage() for record in ctx.records),
            ctx.output,
        )

    def test_cap_clamp_logs_warning(self):
        # 60000 字 / 1 片叶子 → 原始 60000，高于上限 10000 → 触发兜底
        with self.assertLogs(self.LOGGER, level="WARNING") as ctx:
            alloc = allocate_by_structure(60000, {"a": 1})
        self.assertEqual(alloc["a"]["leaf_words"], 10000)
        self.assertTrue(
            any("clamp" in record.getMessage() for record in ctx.records),
            ctx.output,
        )

    def test_no_log_when_clamp_does_not_engage(self):
        # 12000 / Σ叶 6 → 每片 2000，落在 [800, 10000] 内 → 一条日志都不该有
        with self.assertNoLogs(self.LOGGER, level="WARNING"):
            alloc = allocate_by_structure(12000, {"a": 1, "b": 2, "c": 3})
        self.assertEqual(alloc["a"]["leaf_words"], 2000)
        self.assertEqual(alloc["b"]["leaf_words"], 2000)
        self.assertEqual(alloc["c"]["leaf_words"], 2000)


class TestToIntOverflow(SimpleTestCase):
    """``_to_int`` 对不可转换对象一律返回 0 —— 含 ``float('inf')``（OverflowError）。

    ``json.loads`` 默认接受裸 ``Infinity``，所以 LLM/JSON 来的无穷值必须被吞掉，
    不能穿透 ``plan_chapter_targets`` / ``allocate_by_structure``。
    """

    def test_infinite_leaf_count_treated_as_one(self):
        # float('inf') → _to_int 返回 0 → max(1, 0) = 1 片叶子；3200/2 = 1600
        alloc = allocate_by_structure(3200, {"a": float("inf"), "b": 1})
        self.assertEqual(alloc["a"]["leaves"], 1)
        self.assertEqual(alloc["a"]["chapter_words"], 1600)
        self.assertEqual(alloc["a"]["leaf_words"], 1600)

    def test_infinite_total_yields_empty(self):
        self.assertEqual(plan_chapter_targets(float("inf")), {})
        self.assertEqual(allocate_by_structure(float("inf"), {"a": 1}), {})
