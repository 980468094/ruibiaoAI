"""credit_digest 单元测试：Top-K 配额与限流、占位符回填。"""
from datetime import date

from django.test import TestCase

from zhibiao.copilot_tools.credit_index import MaterialItem, clear_index_cache
from zhibiao.copilot_tools.credit_digest import (
    MaterialDigest, MAX_PER_TITLE, PLACEHOLDER_RE, _EXCERPT_RENDER_LEN,
    collect_credit_digest, render_placeholders, used_keys,
)


def _item(key, title, category="other_material", type_label="", url="http://x/a.jpg",
          purpose="", excerpt=""):
    return MaterialItem(
        key=key, category=category, title=title, number="", type_label=type_label,
        valid_to=None, purpose=purpose, content_excerpt=excerpt, file_url=url,
        search_text=f"{title} {type_label} {purpose} {excerpt}".strip(),
    )


class TestPlaceholderRegex(TestCase):
    def test_matches(self):
        self.assertEqual(
            PLACEHOLDER_RE.findall("![a]([[M1]]) ![]( [[M12]] )"), ["M1", "M12"])

    def test_ignores_other_text(self):
        self.assertEqual(PLACEHOLDER_RE.findall("正文没有占位符"), [])

    def test_matches_case_space_and_fullwidth_variants(self):
        """FIX A4：大小写/内部空格/全角数字变体都必须被捕获。

        只认大写 `[[M\\d+]]` 时，`[[m1]]`/`[[M 1]]`/`[[M１]]` 既躲过回填也躲过
        最后的兜底清洗，会原样落进导出的 Word。捕获组返回**原样文本**（见下一条
        测试：不得归一化后冒充规范键）。
        """
        self.assertEqual(
            PLACEHOLDER_RE.findall("[[m1]] [[M 1]] [[M１]] [[m １ ]]"),
            ["m1", "M 1", "M１", "m １"])

    def test_outer_space_variant_captures_canonical_name(self):
        """`[[ M1 ]]` 的外层空格不属于名字 → 捕获 `M1`，等价于规范 token。"""
        self.assertEqual(PLACEHOLDER_RE.findall("[[ M1 ]] [[M1]]"), ["M1", "M1"])

    def test_does_not_match_plain_brackets(self):
        self.assertEqual(
            PLACEHOLDER_RE.findall("[[Meeting]] [[x1]] [[链接]] [[M1\n]]"), [])

    def test_bare_m_body_is_caught(self):
        """`[[M]]`（漏了编号）也是占位符变体，必须被吃掉，不能落进正文。"""
        self.assertEqual(PLACEHOLDER_RE.findall("[[M]] [[m]]"), ["M", "m"])

    def test_image_regex_matches_variants(self):
        """该正则同时捕获 alt 与占位符名（alt 供错图拦截用），故按组比对。"""
        from zhibiao.copilot_tools.credit_digest import _IMAGE_PLACEHOLDER_RE

        def pairs(text):
            return [(m.group("alt"), m.group("name"))
                    for m in _IMAGE_PLACEHOLDER_RE.finditer(text)]

        self.assertEqual(pairs("![x]([[m1]])"), [("x", "m1")])
        self.assertEqual(pairs("前![证书]( [[ M5 ]] )后"), [("证书", "M5")])


class TestRenderPlaceholders(TestCase):
    def setUp(self):
        self.digest = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/a.jpg"},
            keys={"[[M1]]": "qualification:1"},
        )

    def test_replaces_known(self):
        self.assertEqual(
            render_placeholders("![营业执照]([[M1]])", self.digest),
            "![营业执照](http://minio/a.jpg)")

    def test_unknown_degrades_to_pending(self):
        """清单外占位符（如模型编造 [[M99]]）降级为 [待补充]。"""
        out = render_placeholders("![x]([[M99]])", self.digest)
        self.assertIn("[待补充]", out)
        self.assertNotIn("[[M99]]", out)

    def test_leaves_plain_text_untouched(self):
        self.assertEqual(render_placeholders("普通正文", self.digest), "普通正文")

    def test_leaves_ai_generated_image_untouched(self):
        text = "![描述](generate:一张图)"
        self.assertEqual(render_placeholders(text, self.digest), text)

    def test_known_without_attachment_drops_whole_image(self):
        """FIX 3：已知占位符但无附件 → 整段图片语法删除，不留 `![]()` 破图。

        只把 [[M5]] 换成 "" 会留下 `![证书名]()`——空目标图片在导出的 Word 里
        渲染成破图，并不是 docstring 声称的"上下文自然表达"。
        """
        digest = MaterialDigest(
            text="", mapping={}, keys={"[[M5]]": "qualification:5"},
        )
        out = render_placeholders("前文![证书名]([[M5]])后文", digest)
        self.assertEqual(out, "前文后文")
        self.assertNotIn("[[M5]]", out)
        self.assertNotIn("![", out)          # 既无 `![](` 也无 `![证书名](`
        self.assertNotIn("()", out)

    def test_known_without_attachment_drops_spaced_image(self):
        """同上，兼容 `![]( [[M5]] )` 这种带空格的图片写法。"""
        digest = MaterialDigest(
            text="", mapping={}, keys={"[[M5]]": "qualification:5"},
        )
        self.assertEqual(
            render_placeholders("前![]( [[M5]] )后", digest), "前后")

    def test_known_with_attachment_in_image_survives(self):
        """有附件的图片不得被删除，仍走 URL 回填。"""
        self.assertEqual(
            render_placeholders("![营业执照]([[M1]])", self.digest),
            "![营业执照](http://minio/a.jpg)")

    def test_url_with_paren_is_wrapped(self):
        digest = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/a(1).jpg"},
            keys={"[[M1]]": "qualification:1"},
        )
        self.assertIn("<http://minio/a(1).jpg>",
                      render_placeholders("![x]([[M1]])", digest))

    def test_empty_text(self):
        self.assertEqual(render_placeholders("", self.digest), "")

    # ── FIX A4：容错匹配 + fail-closed 降级 ──────────────────────

    def test_lowercase_variant_degrades_to_pending(self):
        """`[[m1]]` 必须被吃掉（不得落进 Word），也不得回填 [[M1]] 的 URL。

        回归点：PLACEHOLDER_RE 原先只认大写，`[[m1]]` 既不被回填、也不被
        copilot_writer 的兜底清洗处理，原样进入导出的 Word。
        """
        out = render_placeholders("![x]([[m1]])", self.digest)
        self.assertIn("[待补充]", out)
        self.assertNotIn("[[m1]]", out)
        self.assertNotIn("minio", out)      # 不猜测、不回填别人的 URL
        self.assertNotIn("http", out)

    def test_interior_space_and_fullwidth_variants_degrade(self):
        for token in ("[[M 1]]", "[[M１]]", "[[m 1]]", "[[m１]]"):
            with self.subTest(token=token):
                out = render_placeholders(f"![x]({token})", self.digest)
                self.assertIn("[待补充]", out)
                self.assertNotIn(token, out)
                self.assertNotIn("http", out)

    def test_outer_space_variant_still_substitutes(self):
        """`[[ M1 ]]` 只是 token 外层空白 → 捕获组仍是 M1，照常回填。

        若按整 token 精确查表，这种写法会被判为未知而降级成 [待补充]，
        在有 mapping 的情况下白丢一张证书。
        """
        self.assertEqual(
            render_placeholders("![x]([[ M1 ]])", self.digest),
            "![x](http://minio/a.jpg)")

    def test_outer_space_attachmentless_still_drops_whole_image(self):
        """外层空格的"已知但无附件"同样整段删除，不留 `![x]()` 破图。"""
        digest = MaterialDigest(
            text="", mapping={}, keys={"[[M5]]": "qualification:5"},
        )
        out = render_placeholders("前![证书]( [[ M5 ]] )后", digest)
        self.assertEqual(out, "前后")
        self.assertNotIn("()", out)


class TestUsedKeys(TestCase):
    def test_returns_stable_keys(self):
        digest = MaterialDigest(
            text="", mapping={"[[M1]]": "u1", "[[M2]]": "u2"},
            keys={"[[M1]]": "qualification:1", "[[M2]]": "patent:9"},
        )
        self.assertEqual(
            used_keys("![]( [[M1]] ) 和 ![x]([[M2]])", digest),
            {"qualification:1", "patent:9"})

    def test_ignores_unknown(self):
        digest = MaterialDigest(text="", mapping={}, keys={})
        self.assertEqual(used_keys("![]( [[M99]] )", digest), set())

    def test_empty_text(self):
        digest = MaterialDigest(text="", mapping={}, keys={})
        self.assertEqual(used_keys("", digest), set())

    def test_variant_is_not_counted_as_used_key(self):
        """FIX A4：容错匹配不得让 `[[m1]]` 冒充 `[[M1]]` 计入跨章去重。

        误报的代价是真实的：该材料会被当成"本章已用"从后续章节排除，
        而正文里其实什么都没插（模型写的是 [[m1]]，回填后是 [待补充]）。
        """
        digest = MaterialDigest(
            text="", mapping={"[[M1]]": "u1"}, keys={"[[M1]]": "qualification:1"},
        )
        self.assertEqual(used_keys("![x]([[m1]]) 和 [[M 1]] 和 [[M１]]", digest), set())
        # 规范 token 仍照常计入
        self.assertEqual(
            used_keys("![x]([[M1]]) 和 [[m1]]", digest), {"qualification:1"})


class TestCollectCreditDigest(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary, Qualification, OtherMaterial
        from dvadmin.system.models import FileList
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="digest测试库")
        # 必须给夹具挂**真实附件**：否则 get_file_url(None) 恒返回 ""，
        # digest.mapping 永远为空，test_mapping_maps_placeholder_to_url
        # 就退化成空循环（断言形同虚设），测不到占位符→URL 的映射。
        qms_file = FileList.objects.create(
            name="质量管理体系认证证书.pdf",
            file_url="media/files/digest/qms.pdf",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
        )
        report_file = FileList.objects.create(
            name="型式试验合格证书.pdf",
            file_url="media/files/digest/type_test.pdf",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
        )
        self.qms = Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            file_list=qms_file,
        )
        self.report = OtherMaterial.objects.create(
            library=self.lib, title="型式试验合格证书", number="", o_type="质量检测报告类",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            file_list=report_file,
        )

    def test_empty_for_falsy_company_id(self):
        digest = collect_credit_digest(0, "体系认证", "")
        self.assertEqual(digest.text, "")
        self.assertEqual(digest.mapping, {})

    def test_empty_for_missing_library(self):
        digest = collect_credit_digest(999999, "体系认证", "")
        self.assertEqual(digest.text, "")

    def test_digest_contains_placeholder_list_without_urls(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        self.assertIn("[[M1]]", digest.text)
        self.assertIn("质量管理体系认证证书", digest.text)
        self.assertNotIn("http", digest.text)   # 清单里不得出现 URL

    def test_mapping_maps_placeholder_to_url(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        self.assertTrue(digest.mapping)         # 测试数据有 file_list 时非空
        for placeholder in digest.mapping:
            self.assertTrue(placeholder.startswith("[[M"))
            self.assertIn(placeholder, digest.text)

    def test_keys_are_stable_ids(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        self.assertTrue(digest.keys)
        for key in digest.keys.values():
            self.assertRegex(key, r"^[a-z_]+:\d+$")

    def test_budget_truncates(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "", budget=40)
        self.assertLessEqual(len(digest.text), 200)

    def test_budget_holds_with_long_numbers_and_valid_to(self):
        """FIX 1 回归：成本必须等于真实渲染行，长编号/有效期至都要计入。

        旧式 `_BASE_COST + title + type_label` 漏算 `编号{number}` 与
        `有效期至{valid_to}`；number 是自由文本，实际常是 18-23 字符的长串
        （统一社会信用代码 / 专利号 / 身份证号）。旧估算下这里 130 条全部放行，
        实出约 9.6k 字符——预算 8000 形同虚设。
        """
        from credit_library.models import CreditLibrary, Qualification
        lib = CreditLibrary.objects.create(name="预算-长编号")
        for i in range(130):
            Qualification.objects.create(
                library=lib, name=f"统一社会信用代码证书（第{i:03d}批）",
                number=f"91330100MA2GXQ8W{i:05d}", q_type="体系认证",
                valid_from=date(2020, 1, 1), valid_to=date(2099, 12, 31),
            )
        clear_index_cache()
        budget = 8000
        digest = collect_credit_digest(lib.id, "体系认证", "", budget=budget)
        self.assertNotEqual(digest.text, "")            # 非空跑：确实选了条目
        self.assertEqual(digest.text.count("\n") + 1, len(digest.keys))
        self.assertLessEqual(len(digest.text), budget)  # 真实渲染长度受预算约束

    def test_budget_holds_with_rendered_purpose_and_excerpt(self):
        """FIX A1 回归：purpose/截断摘录加长行后，预算仍约束**真实渲染长度**。

        `_select` 的成本取自 `_line` 本身（不是手写求和），所以新增字段自动计入；
        本测试钉住该不变量——一旦有人把成本换回字段拼凑，超支会立刻在此暴露。
        """
        from credit_library.models import CreditLibrary, Qualification
        unit = "经营范围：电力设备研发、生产与销售。"   # 18 字符
        lib = CreditLibrary.objects.create(name="预算-正文渲染")
        for i in range(40):
            Qualification.objects.create(
                library=lib, name=f"体系认证证书（第{i:03d}批）",
                number=f"91330100MA2GXQ8W{i:05d}", q_type="体系认证",
                purpose="授权代表", ocr_result=unit * 40,
                valid_from=date(2020, 1, 1), valid_to=date(2099, 12, 31),
            )
        clear_index_cache()
        budget = 3000
        digest = collect_credit_digest(lib.id, "体系认证", "", budget=budget)
        self.assertNotEqual(digest.text, "")                       # 非空跑
        self.assertEqual(digest.text.count("\n") + 1, len(digest.keys))
        self.assertLessEqual(len(digest.text), budget)
        reps = _EXCERPT_RENDER_LEN // len(unit)
        self.assertGreaterEqual(reps, 2)
        self.assertIn(unit * reps, digest.text)                    # 摘录确实进了行
        self.assertNotIn(unit * (reps + 1), digest.text)           # 且被 cap 截断

    def test_max_per_title_limits_flood(self):
        from credit_library.models import Qualification
        for _ in range(20):
            Qualification.objects.create(
                library=self.lib, name="同名字段证书", number="",
                q_type="体系认证", valid_from=date(2020, 1, 1),
                valid_to=date(2099, 1, 1),
            )
        clear_index_cache()
        digest = collect_credit_digest(self.lib.id, "体系认证", "", budget=100000)
        self.assertLessEqual(digest.text.count("同名字段证书"), MAX_PER_TITLE)

    def test_other_material_reachable_via_digest(self):
        """回归点：OtherMaterial 原先无查询入口，必须能进清单。"""
        digest = collect_credit_digest(
            self.lib.id, "试验设备型式试验能力证明", "")
        self.assertIn("型式试验合格证书", digest.text)

    def test_digest_empty_when_routed_category_absent(self):
        """回归点（任务 169）：命中类别在本库没有材料时，必须明说「没有」。

        本章 '110kV变压器型式试验报告…' 路由到 other_material，而库 7 的
        OtherMaterial 为 0 条。旧行为下 round2 会把无关类别按分数一路填满预算
        （实测 80/80 全进、预算 8000 只用了 5503），模型面对一屏知识产权材料
        无从判断"清单里没有"，只能抓第一个占位符兜底——营业执照就是这样被贴进
        型式试验报告章节的。
        """
        from credit_library.models import CreditLibrary, Qualification
        from zhibiao.copilot_tools.credit_digest import _NO_MATERIAL_HINT
        lib = CreditLibrary.objects.create(name="无试验材料库")
        Qualification.objects.create(
            library=lib, name="质量管理体系认证证书", number="",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        clear_index_cache()
        digest = collect_credit_digest(lib.id, "110kV变压器型式试验报告", "")
        self.assertEqual(digest.text, _NO_MATERIAL_HINT)
        self.assertEqual(digest.mapping, {})
        self.assertEqual(digest.keys, {})
        self.assertNotIn("[[M", digest.text)   # 提示行不得含任何占位符

    def test_digest_hard_filters_to_routed_category(self):
        """命中类别之外的材料不得进清单（原设计为跨类别按分数填充）。

        夹具里 '型式试验合格证书' 属于 other_material，本章 '体系认证' 路由到
        qualification —— 它不该出现在清单里，更不该拿到占位符被模型误用。
        """
        digest = collect_credit_digest(self.lib.id, "体系认证", "", budget=100000)
        self.assertIn("质量管理体系认证证书", digest.text)
        self.assertNotIn("型式试验合格证书", digest.text)

    def test_url_in_number_field_is_scrubbed(self):
        """FIX 5 回归：`编号` 是自由文本表单字段，粘进 URL 不得进 digest.text。

        这条不变量（"URL 零次经过模型"）原先只靠数据干净来兜底：
        `_line` 把 number 原样渲染，用户把预签名 URL 填进编号栏，
        URL 就会绕过 mapping 直接落进清单正文。
        """
        from credit_library.models import Qualification
        Qualification.objects.create(
            library=self.lib, name="带链接编号的证书",
            number="http://evil.example.com/cert.pdf?X-Amz-Signature=deadbeef",
            q_type="体系认证", valid_from=date(2020, 1, 1),
            valid_to=date(2099, 1, 1),
        )
        clear_index_cache()
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        self.assertIn("带链接编号的证书", digest.text)   # 非空跑：该条确实入选
        self.assertIn("[[M1]]", digest.text)
        self.assertNotIn("http", digest.text)
        self.assertNotIn("evil.example.com", digest.text)


    def test_no_duplicate_items_in_digest(self):
        """回归点：round2 会把 round1 已取中的同一条目**再加一遍**。

        '体系认证' 路由命中 qualification，round1 保底取走质量体系证书；
        round2 按全局分数填充时 _try_add 只查同标题计数、不查是否已选，
        于是同一条目拿到第二个占位符（实测日志 '选中 3/2 条'），
        模型据此把同一张证书插图两次。
        """
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        keys = list(digest.keys.values())
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(digest.keys), len(set(digest.keys.values())))
        # 夹具共 2 条，不应出现 3 个占位符
        self.assertLessEqual(len(digest.keys), 2)


class TestJoinWithinBudgetHeader(TestCase):
    """FIX 2 回归：表头判据是 total > 实际列出条数，不是 total > len(parts)。

    旧判据只在 total 超过调用方传入的切片长度时才报"已列出前 M 条"，而
    parts 往往已被条数上限（如 50）截过。于是 total=20、字符预算只装下 7 条时
    一声不吭，调用方拿到的残缺清单被当成完整结果（技术标 prompt 里的标题正是
    "(资信库查询结果,可直接采用)"）。
    """

    def test_header_when_budget_drops_items_though_total_matches_parts(self):
        from zhibiao.copilot_tools.base import join_within_budget
        parts = ["A" * 10, "B" * 10, "C" * 10]
        # total == len(parts) == 3，但预算 22 只装得下 2 条（10 + 2 + 10）
        out = join_within_budget(parts, 3, 22)
        self.assertTrue(
            out.startswith("共 3 条，已列出前 2 条。\n\n"), f"缺表头: {out!r}")
        self.assertNotIn("C" * 10, out)

    def test_header_m_is_actually_listed_count(self):
        from zhibiao.copilot_tools.base import join_within_budget
        parts = ["x" * 100] * 20
        # 100 + 2 + 100 = 202 装下 2 条；第 3 条 304 > 250 → 整条丢弃
        out = join_within_budget(parts, 20, 250)
        self.assertTrue(
            out.startswith("共 20 条，已列出前 2 条。\n\n"), f"缺表头: {out!r}")

    def test_item_cap_omission_still_reports(self):
        """条数上限造成的省略（total > len(parts)）必须继续报表头。"""
        from zhibiao.copilot_tools.base import join_within_budget
        out = join_within_budget(["【A】x"], 7, 1000)
        self.assertEqual(out, "共 7 条，已列出前 1 条。\n\n【A】x")

    def test_no_header_when_nothing_omitted(self):
        from zhibiao.copilot_tools.base import join_within_budget
        self.assertEqual(
            join_within_budget(["【A】x", "【B】y"], 2, 1000), "【A】x\n\n【B】y")

    def test_empty_parts(self):
        from zhibiao.copilot_tools.base import join_within_budget
        self.assertEqual(join_within_budget([], 0, 100), "")
        self.assertEqual(join_within_budget([], 3, 100), "共 3 条，已列出前 0 条。\n\n")


class TestSelectDeduplicates(TestCase):
    """_select 去重回归：路由保底的条目不得被 round2 重复取中。"""

    @staticmethod
    def _scored(items):
        """构造降序打分：列表首条分数最高。"""
        return [(it, float(len(items) - i)) for i, it in enumerate(items)]

    def test_route_matched_top_item_not_duplicated(self):
        from zhibiao.copilot_tools.credit_digest import _select
        top = _item("qualification:1", "质量管理体系认证证书",
                    category="qualification")
        other = _item("other_material:2", "型式试验合格证书")
        picked = _select(
            self._scored([top, other]), {"qualification"}, budget=100000)
        keys = [it.key for it in picked]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(keys, ["qualification:1", "other_material:2"])

    def test_route_quota_still_met_for_other_categories(self):
        """去重只影响重复条目，不得动摇其他类别的路由保底配额。"""
        from zhibiao.copilot_tools.credit_digest import (
            _ROUTE_MIN_QUOTA, _select,
        )
        items = [
            _item("qualification:1", "质量管理体系认证证书",
                  category="qualification"),
            _item("patent:p1", "一种施工方法", category="patent"),
            _item("patent:p2", "一种检测装置", category="patent"),
            _item("patent:p3", "一种吊装工装", category="patent"),
        ]
        picked = _select(
            self._scored(items), {"qualification", "patent"}, budget=100000)
        by_cat = {}
        for it in picked:
            by_cat[it.category] = by_cat.get(it.category, 0) + 1
        self.assertGreaterEqual(by_cat.get("qualification", 0), 1)
        self.assertGreaterEqual(by_cat.get("patent", 0), _ROUTE_MIN_QUOTA)
        keys = [it.key for it in picked]
        self.assertEqual(len(keys), len(set(keys)))

    def test_full_budget_still_filled_without_duplicates(self):
        """去重后 round2 仍应继续填充后续未选条目攒满预算能力。"""
        from zhibiao.copilot_tools.credit_digest import _select
        items = [
            _item("qualification:1", "质量管理体系认证证书",
                  category="qualification"),
            _item("qualification:2", "环境管理体系认证证书",
                  category="qualification"),
            _item("honor:h1", "鲁班奖", category="honor"),
        ]
        picked = _select(
            self._scored(items), {"qualification"}, budget=100000)
        self.assertEqual(
            [it.key for it in picked],
            ["qualification:1", "qualification:2", "honor:h1"])


class TestSelectCostUsesRenderedLine(TestCase):
    """预算核验（FIX A1）：`_select` 的成本必须来自 `_line` 的**真实渲染行**。

    若成本退回"名称+类型"的手写求和，A1 新增的 purpose / content_excerpt 就不
    计入预算，预算形同虚设（旧版正是这样被 18-23 字符的编号打穿过一次）。
    本类用 70 字摘录把真实行撑到远超名称估算，让成本函数无可遁形。
    """

    def test_cost_tracks_rendered_line_not_name_only_estimate(self):
        from zhibiao.copilot_tools.credit_digest import (
            _select, _line, _DUMMY_PLACEHOLDER, _LINE_SEP_COST,
        )
        items = [
            _item(f"other_material:{i}", f"证书{i}", purpose="授权代表",
                  excerpt="甲" * _EXCERPT_RENDER_LEN)
            for i in range(1, 4)
        ]
        cost = len(_line(items[0], _DUMMY_PLACEHOLDER)) + _LINE_SEP_COST
        budget = cost * 2                    # 恰好装下 2 条真实行
        scored = [(it, float(len(items) - i)) for i, it in enumerate(items)]

        picked = _select(scored, set(), budget)
        self.assertEqual([it.key for it in picked], ["other_material:1",
                                                     "other_material:2"])
        # 真实渲染长度（非 dummy）仍受预算约束
        rendered = "\n".join(
            _line(it, f"[[M{i}]]") for i, it in enumerate(picked, start=1))
        self.assertLessEqual(len(rendered), budget)
        # 该测试有牙齿：按"只算名称"的旧式估算，3 条都进不了预算门槛
        name_only = len(_DUMMY_PLACEHOLDER) + len(" · 证书1") + _LINE_SEP_COST
        self.assertLess(name_only * 3, budget)


class TestLineRendersSubstance(TestCase):
    """FIX A1：purpose 与 content_excerpt（截断）必须渲染进清单行。

    阶段2 无工具，本清单是模型唯一的资信材料来源。只渲染名称/类型/编号/有效期时，
    「法定代表人姓名/注册资本/住所/经营范围/合同金额/甲方/OCR 报告编号」这些
    唯一正确答案的字段模型根本看不到，只能写 [待补充] 或编造。
    """

    def setUp(self):
        from credit_library.models import CreditLibrary, Qualification
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="A1-正文渲染")
        self.prefix = "法定代表人姓名张三 注册资本伍佰万元 住所杭州市西湖区"
        self.body = "经" * 300
        Qualification.objects.create(
            library=self.lib, name="法定代表人身份证明", number="",
            q_type="身份证明", purpose="法人", ocr_result=self.prefix + self.body,
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )

    def _digest(self, **kw):
        # 标题必须路由到材料所在类别（qualification）：清单只收录路由命中类别的
        # 条目。'法定代表人身份证明' 单独用会路由到 personnel，而夹具材料存在
        # Qualification 表（category=qualification），跨类别条目进不了清单。
        return collect_credit_digest(
            self.lib.id, "资格证明材料（法定代表人身份证明）", "", **kw)

    def test_purpose_and_excerpt_are_rendered(self):
        digest = self._digest()
        self.assertIn("[[M1]]", digest.text)
        self.assertIn("法人", digest.text)          # purpose 原先完全不可见
        self.assertIn(self.prefix, digest.text)     # 正文前段原先完全不可见

    def test_excerpt_is_visibly_capped(self):
        digest = self._digest()
        expected = (self.prefix + self.body)[:_EXCERPT_RENDER_LEN]
        self.assertEqual(len(expected), _EXCERPT_RENDER_LEN)
        self.assertIn(expected, digest.text)
        self.assertNotIn(expected + "经", digest.text)   # cap 之外的尾部不得渲染
        self.assertNotIn(self.prefix + self.body, digest.text)

    def test_line_stays_single_line(self):
        """OCR 正文含换行时也必须折叠：一条材料 = 一行（行数须与占位符数一致）。"""
        from credit_library.models import Qualification
        Qualification.objects.create(
            library=self.lib, name="带换行的报告", number="",
            q_type="检测报告", purpose="检测",
            ocr_result="报告编号：ABC-123\n结论：合格\n签发日期：2024-05-06",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        clear_index_cache()
        digest = self._digest(budget=100000)
        self.assertEqual(digest.text.count("\n") + 1, len(digest.keys))
        self.assertIn("报告编号：ABC-123 结论：合格 签发日期：2024-05-06", digest.text)

    def test_excerpt_containing_url_is_scrubbed(self):
        """自检项：新增的 excerpt/purpose 渲染是自由文本进 prompt 的**新路径**，
        必须同样被 _scrub 覆盖（否则 OCR 里的链接会绕过 mapping 落进清单）。"""
        from credit_library.models import Qualification
        Qualification.objects.create(
            library=self.lib, name="含链接的报告", number="",
            q_type="检测报告", purpose="检测",
            ocr_result="报告链接 http://minio.internal/x.pdf?X-Amz-Signature=deadbeef",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        Qualification.objects.create(
            library=self.lib, name="purpose 带链接的证书", number="",
            q_type="检测报告",
            purpose="见 http://minio.internal/y.pdf?X-Amz-Signature=cafebabe",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        clear_index_cache()
        digest = self._digest(budget=100000)
        self.assertIn("含链接的报告", digest.text)     # 非空跑：该条确实入选
        self.assertIn("purpose 带链接的证书", digest.text)
        self.assertNotIn("http", digest.text)
        self.assertNotIn("Amz-Signature", digest.text)
        self.assertNotIn("minio.internal", digest.text)
        # 含 URL 的整个字段被丢弃，但条目本身与其名称仍在（文字引用不丢）
        self.assertNotIn("报告链接", digest.text)


class TestExcludeKeys(TestCase):
    """FIX A2：服务端确定性跨章去重（exclude_keys）。

    契约（part B 依赖）：参数名 exclude_keys、可关键字传参、默认 None；
    剔除发生在打分之前，被排除的条目既不占预算也不拿占位符、不可被重新选中。
    """

    def setUp(self):
        from credit_library.models import CreditLibrary, Qualification
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="排除测试库")
        # 两条材料都必须是**路由命中类别**（qualification）的成员。
        # 清单只收录路由命中类别的条目（见 collect_credit_digest 的硬过滤）：
        # 本章标题 '体系认证' 路由到 qualification，原先拿 OtherMaterial 当
        # "另一条材料"时它根本进不了清单，见证不了任何东西。
        # 两条长度不同：较长的那条分数更高、先入选。
        self.q = Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        self.other = Qualification.objects.create(
            library=self.lib, name="环境管理体系认证证书", number="",
            q_type="体系认证",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )

    def _all(self):
        return collect_credit_digest(self.lib.id, "体系认证", "", budget=100000)

    def test_signature_contract(self):
        """契约钉子：名字、默认值、可关键字传参。"""
        import inspect
        sig = inspect.signature(collect_credit_digest)
        self.assertIn("exclude_keys", sig.parameters)
        self.assertIsNone(sig.parameters["exclude_keys"].default)
        # 不传 exclude_keys 时行为与旧调用完全一致
        self.assertEqual(
            self._all().text,
            collect_credit_digest(self.lib.id, "体系认证", "").text)

    def test_excluded_key_absent_from_text_and_keys(self):
        key = f"qualification:{self.q.id}"
        digest = collect_credit_digest(
            self.lib.id, "体系认证", "", budget=100000,
            exclude_keys=(k for k in [key]),      # 任意可迭代
        )
        self.assertNotIn(key, digest.keys.values())
        self.assertNotIn("质量管理体系认证证书", digest.text)
        self.assertIn("环境管理体系认证证书", digest.text)   # 非空跑：其余材料照常入选

    def test_accepts_single_string(self):
        """传单个字符串按"一个 key"处理，不被逐字符拆开。"""
        key = f"qualification:{self.q.id}"
        digest = collect_credit_digest(
            self.lib.id, "体系认证", "", budget=100000, exclude_keys=key)
        self.assertNotIn(key, digest.keys.values())
        self.assertIn("环境管理体系认证证书", digest.text)

    def test_excluded_key_is_not_reselected_by_round2(self):
        """被排除的条目拿不到占位符，也不会在 round2 按分数填充时复活。"""
        key = f"qualification:{self.q.id}"
        digest = collect_credit_digest(
            self.lib.id, "体系认证", "", budget=100000, exclude_keys={key})
        self.assertEqual(list(digest.keys.values()), [f"qualification:{self.other.id}"])

    def test_freed_budget_lets_other_material_take_its_place(self):
        """排除掉占住预算的材料后，原先被预算挡下的材料得以入选。"""
        full = self._all()
        lines = full.text.split("\n")
        self.assertEqual(len(lines), 2)
        # 预算 ≈ 最长行 + 3（_line 成本 = 真实行 + 占位符上界差 + 分隔符）
        budget = max(len(lines[0]), len(lines[1])) + 3
        tight = collect_credit_digest(self.lib.id, "体系认证", "", budget=budget)
        self.assertEqual(len(tight.keys), 1)              # 绑定时只有一条能入选
        occupied = next(iter(tight.keys.values()))

        freed = collect_credit_digest(
            self.lib.id, "体系认证", "", budget=budget, exclude_keys={occupied})
        self.assertEqual(len(freed.keys), 1)              # 被排除条目不占预算
        self.assertNotIn(occupied, freed.keys.values())
        self.assertLessEqual(len(freed.text), budget)

    def test_none_and_empty_set_mean_no_exclusion(self):
        base = self._all()
        self.assertNotEqual(base.text, "")
        for empty in (None, set(), frozenset(), [], ()):
            with self.subTest(exclude_keys=empty):
                digest = collect_credit_digest(
                    self.lib.id, "体系认证", "", budget=100000,
                    exclude_keys=empty)
                self.assertEqual(digest.text, base.text)
                self.assertEqual(list(digest.keys.items()),
                                 list(base.keys.items()))
                self.assertEqual(list(digest.mapping.items()),
                                 list(base.mapping.items()))

    def test_excluding_everything_returns_empty_digest(self):
        digest = collect_credit_digest(
            self.lib.id, "体系认证", "", budget=100000,
            exclude_keys=set(self._all().keys.values()))
        self.assertEqual(digest.text, "")
        self.assertEqual(digest.keys, {})
        self.assertEqual(digest.mapping, {})

    def test_invalid_exclude_keys_fails_open(self):
        """入参非法（不可迭代）时仍 fail-open：返回空清单，绝不抛出。"""
        digest = collect_credit_digest(
            self.lib.id, "体系认证", "", exclude_keys=123)
        self.assertIsInstance(digest, MaterialDigest)
        self.assertEqual(digest.text, "")


class TestSelectDeterminism(TestCase):
    """FIX A3：round1 迭代 `routed`（set）的顺序随 PYTHONHASHSEED 逐进程变化。

    谁先拿到保底配额会改变 [[M1]]..[[Mn]] 的编号与最终入选集合——同一章两次
    运行产出不同清单（只有预算不绑定时才碰巧稳定）。
    """

    @staticmethod
    def _scored():
        items = [
            _item("qualification:1", "质量管理体系认证证书",
                  category="qualification"),
            _item("patent:p1", "一种施工方法", category="patent"),
            _item("honor:h1", "鲁班奖", category="honor"),
            _item("finance:f1", "财务审计报告", category="finance"),
        ]
        return [(it, float(len(items) - i)) for i, it in enumerate(items)]

    def test_set_and_explicitly_sorted_categories_agree(self):
        """与"显式按 sorted 顺序迭代"的参照实现逐条一致。

        若 _select 内部退回 `for category in routed`（set 原序），两条链路结果
        在绝大多数 PYTHONHASHSEED 下都会不同。
        """
        from zhibiao.copilot_tools.credit_digest import _select
        routed = {"qualification", "patent", "honor", "finance"}
        from_set = [it.key for it in _select(self._scored(), routed, 100000)]
        from_sorted = [it.key for it in _select(self._scored(), sorted(routed), 100000)]
        self.assertEqual(from_set, from_sorted)

    def test_budget_bound_numbering_is_reproducible(self):
        from zhibiao.copilot_tools.credit_digest import (
            _select, _line, _DUMMY_PLACEHOLDER, _LINE_SEP_COST,
        )
        scored = self._scored()
        routed = {"qualification", "patent", "honor", "finance"}
        # 预算只够 2 条 —— 绑定状态下编号才真正依赖类别顺序
        budget = (len(_line(scored[0][0], _DUMMY_PLACEHOLDER))
                  + _LINE_SEP_COST) * 2 + 1
        first = _select(scored, routed, budget)
        self.assertEqual(len(first), 2)
        # 每类各 1 条、配额 3 未用满 → 入选类别必是字典序最靠前的两个
        self.assertEqual([it.category for it in first], sorted(routed)[:2])
        for _ in range(5):
            self.assertEqual([it.key for it in _select(scored, routed, budget)],
                             [it.key for it in first])

    def test_digest_text_and_key_order_stable_across_calls(self):
        """集成层：同一输入重复调用，清单文本与 key 顺序逐字节一致。"""
        from credit_library.models import CreditLibrary, Qualification
        clear_index_cache()
        lib = CreditLibrary.objects.create(name="确定性测试库")
        for i in range(12):
            Qualification.objects.create(
                library=lib, name=f"体系认证证书（{i:02d}）",
                number=f"00{i:03d}Q", q_type="体系认证",
                purpose="授权代表", ocr_result="经营范围：设备制造。" * 6,
                valid_from=date(2020, 1, 1), valid_to=date(2099, 12, 31),
            )
        clear_index_cache()
        budget = 600          # 绑定预算：顺序敏感
        first = collect_credit_digest(lib.id, "体系认证 资质 荣誉", "", budget=budget)
        self.assertNotEqual(first.text, "")
        for _ in range(5):
            again = collect_credit_digest(
                lib.id, "体系认证 资质 荣誉", "", budget=budget)
            self.assertEqual(first.text, again.text)
            self.assertEqual(list(first.keys.items()), list(again.keys.items()))
            self.assertEqual(list(first.mapping.items()), list(again.mapping.items()))


class TestAltMaterialGuard(TestCase):
    """R5 回填一致性体检：alt 与材料名对不上即为疑似错图。

    首期 **只告警、不改正文**（warn-only），先观察真实章节的误报率，
    确认阈值可靠后再升级为拦截。
    """

    #: (alt, 材料名, 是否应判为相关)。两侧都由实测标定 —— 尤其下面两条
    #: 「必须拦下」是任务 169 的真实错配（M1=营业执照 被贴进型式试验报告章节）。
    CALIBRATION = [
        ("110kV变压器型式试验报告", "示例变压器股份有限公司 营业执照 / 企业基本信息", False),
        ("110kV变压器短路电流承受试验报告", "示例变压器股份有限公司 营业执照 / 企业基本信息", False),
        ("营业执照", "示例变压器股份有限公司 营业执照 / 企业基本信息", True),
        ("企业营业执照", "示例变压器股份有限公司 营业执照 / 企业基本信息", True),
        ("110kV变压器型式试验报告", "型式试验报告 质量检测报告类", True),
        ("ISO9001质量管理体系认证证书", "质量管理体系认证证书 体系认证", True),
    ]

    def test_predicate_matches_calibration(self):
        from zhibiao.copilot_tools.credit_digest import _alt_matches_material
        for alt, material, expected in self.CALIBRATION:
            with self.subTest(alt=alt, material=material):
                self.assertEqual(_alt_matches_material(alt, material), expected)

    def test_predicate_fails_open_when_incomparable(self):
        from zhibiao.copilot_tools.credit_digest import _alt_matches_material
        self.assertTrue(_alt_matches_material("", "材料名"))
        self.assertTrue(_alt_matches_material("说明", ""))

    def _digest(self):
        return MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/license.jpg"},
            keys={"[[M1]]": "company:1"},
            names={"[[M1]]": "示例变压器股份有限公司 营业执照 / 企业基本信息"},
        )

    def test_render_blocks_mismatched_alt(self):
        """错图拦截：说明与材料对不上 → 降级 [待补充]，**不得**回填那张图。

        这是「缺材料就标注、不能乱填」在机制上的落点：宁可留 [待补充]，
        也不让营业执照出现在型式试验报告章节里。
        """
        with self.assertLogs(
                "zhibiao.copilot_tools.credit_digest", level="WARNING") as cm:
            out = render_placeholders(
                "![110kV变压器型式试验报告]([[M1]])", self._digest(),
                "1.2 110kV变压器型式试验报告")
        self.assertIn("[待补充]", out)
        self.assertNotIn("license.jpg", out)      # 营业执照不得回填
        self.assertNotIn("![", out)               # 整段图片语法已被替换
        self.assertTrue(any("不匹配" in m for m in cm.output))

    def test_render_silent_when_alt_matches(self):
        with self.assertNoLogs(
                "zhibiao.copilot_tools.credit_digest", level="WARNING"):
            out = render_placeholders(
                "![营业执照]([[M1]])", self._digest(), "1.1 企业营业执照")
        self.assertIn("license.jpg", out)

    def test_digest_carries_material_names(self):
        """names 是体检的输入；没有它体检无从比较（会整体 fail-open 静默通过）。"""
        from credit_library.models import CreditLibrary, Qualification
        lib = CreditLibrary.objects.create(name="names测试库")
        Qualification.objects.create(
            library=lib, name="质量管理体系认证证书", number="",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        clear_index_cache()
        digest = collect_credit_digest(lib.id, "体系认证", "")
        self.assertEqual(
            digest.names.get("[[M1]]"), "质量管理体系认证证书 体系认证")


class TestTitleOnlyRouting(TestCase):
    """company 类目只认**标题**命中。

    写作要点常把「营业执照」当"报告包含哪些栏目"的顺带词写出来，不该把整章
    路由到 company —— 该类目下唯一一条就是营业执照，一旦路由命中它必拿 [[M1]]。
    """

    TITLE = "1.7 全国企业信用信息公示系统报告"
    CTX = ("提供在全国企业信用信息公示系统查询的企业信用信息公示报告，"
           "报告包含营业执照信息、列入经营异常名录信息和列入严重违法失信企业名单信息。")

    def test_licence_mentioned_only_in_context_does_not_route_company(self):
        from zhibiao.copilot_tools.credit_routing import route_categories
        combined = f"{self.TITLE}\n{self.CTX}"
        self.assertNotIn("company", route_categories(combined, title_text=self.TITLE))
        # 单参调用保持旧语义（词表单测依赖它），只有显式传标题时才收窄
        self.assertIn("company", route_categories(combined))

    def test_licence_chapter_still_routes_company(self):
        """收窄不得误伤：本章主题就是营业执照时必须照常路由。"""
        from zhibiao.copilot_tools.credit_routing import route_categories
        title = "1.1 企业营业执照"
        self.assertIn("company", route_categories(f"{title}\n直接放执照图片", title_text=title))


class TestCreditReportChapterRetrieval(TestCase):
    """回归（任务 169 第二例）：公示系统报告章节必须召回公示/信用材料。

    修复前：要点里的「报告包含营业执照信息」把整章路由到 company，营业执照
    拿到 [[M1]]；而真正的公示系统报告材料当时也不在库 7（已由
    `manage.py copy_other_materials --all` 补齐）。
    """

    def setUp(self):
        from credit_library.models import CompanyInfo, CreditLibrary, OtherMaterial
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="公示材料库")
        CompanyInfo.objects.create(
            library=self.lib, company_name="示例变压器股份有限公司",
            unified_social_credit_code="91320000XXXXXXXXXX",
            established_at=date(2000, 1, 1))
        for name in ("国家企业信用信息公示系统-经营异常名录查询",
                     "国家企业信用信息公示系统-严重违法失信查询",
                     "信用中国-失信人查询结果证明"):
            OtherMaterial.objects.create(
                library=self.lib, title=name, o_type="其他",
                valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1))

    def test_returns_credit_materials_and_excludes_licence(self):
        digest = collect_credit_digest(
            self.lib.id, TestTitleOnlyRouting.TITLE, TestTitleOnlyRouting.CTX)
        self.assertIn("国家企业信用信息公示系统-经营异常名录查询", digest.text)
        self.assertIn("信用中国-失信人查询结果证明", digest.text)
        # 核心断言：营业执照不得出现在本章清单里（修复前它正是 [[M1]]）
        self.assertFalse(
            [k for k, v in digest.names.items() if "营业执照" in v],
            f"营业执照混入了本章清单: {digest.names}")
